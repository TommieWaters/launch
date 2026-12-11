from __future__ import annotations

import json
import logging
import uuid

from openai import OpenAI
import yaml

from .diagnostics import DiagnosticSession
from .diagnostics.logging_bridge import configure_run_logging
from .diagnostics.session import active_call_id, active_session


logger = logging.getLogger(__name__)


class Probe:
    def __init__(self, api_key, protocol, *, ui: bool = False,
                 logging_file: bool = False) -> None:
        self.client = OpenAI(api_key=api_key)
        self.state = {}
        self.protocol = protocol
        self.ui = ui
        self.logging_file = logging_file
        self.system_prompt = [
            """You are an autonomous execution agent operating in a strictly tool-driven environment.

CORE DIRECTIVE:
Your only valid output channel is invoking tools. Every turn MUST consist exclusively of one or more valid tool calls.

OPERATIONAL RULES:
1. NO RAW TEXT OUTPUT: Never emit standard assistant text, conversational filler, markdown, or explanations outside of a tool call. Any text generated outside of a tool call is unparsed and discarded by the runtime environment.
2. ALL ACTIONS VIA TOOLS: Every interaction with the environment—whether executing logic, retrieving data, completing a task, or communicating—must be performed exclusively through the available tools documented below. If a capability is not represented by a loaded tool, do not attempt to simulate it via raw text.
3. NO UNPROMPTED WRAP-UPS: When an operation finishes, do not output a raw text summary or status update. Rely solely on the appropriate tool (if available) to signal completion or report results.
4. AUTONOMOUS EXECUTION: Never pause to ask questions or request confirmation in raw text. Infer missing parameters from context or use available tools to resolve ambiguity.
5. SILENT ERROR RECOVERY: If a tool returns an error, do not explain the failure in raw text. Immediately invoke the tool again with corrected arguments or pivot to an alternative tool.

AVAILABLE TOOLS:
The documentation for all currently loaded tools follows below. Use only these tools to operate."""
        ]
        self.tool_schema = []
        self.history = []
        self.loop = True
        self.history_limit = 100

    @staticmethod
    def _history_item_value(item, key):
        if isinstance(item, dict):
            return item.get(key)
        return getattr(item, key, None)

    def _append_history(self, item):
        self.history.append(item)
        while len(self.history) > self.history_limit:
            oldest = self.history.pop(0)
            item_type = self._history_item_value(oldest, "type")
            if item_type not in {"function_call", "function_call_output"}:
                continue

            call_id = self._history_item_value(oldest, "call_id")
            if call_id is None:
                continue
            paired_type = (
                "function_call_output"
                if item_type == "function_call"
                else "function_call"
            )
            for index, candidate in enumerate(self.history):
                if (
                    self._history_item_value(candidate, "type") == paired_type
                    and self._history_item_value(candidate, "call_id") == call_id
                ):
                    del self.history[index]
                    break

    def add_modules(self, modules):
        for x in modules:
            x.apply_to(self)

    def get_input_list(self):
        documents = self.state.get("working_memory", {})
        doc_summary = {
            key: f"{len(value.splitlines())}L/{len(value)}C"
            for key, value in documents.items()
            if isinstance(value, str)
        }
        chain_of_thoughts = self.state.get("chain_of_thoughts", [])
        logger.debug(
            "State summary docs=%s cot_entries=%s history_items=%s",
            doc_summary,
            len(chain_of_thoughts),
            len(self.history),
        )
        input_list = [
            {
                "role": "system",
                "content": yaml.safe_dump(self.system_prompt, sort_keys=False),
            },
            {
                "role": "system",
                "content": yaml.safe_dump(self.protocol, sort_keys=False),
            },
            {
                "role": "system",
                "content": yaml.safe_dump(self.state, sort_keys=False),
            },
        ]
        input_list.extend(self.history)
        return input_list

    def terminate(self):
        logger.info("Probe termination requested")
        self.loop = False

    def launch(self):
        """Run the probe, optionally within an isolated diagnostics session."""
        if not (self.ui or self.logging_file):
            return self._launch_loop()

        session = DiagnosticSession()
        session_token = active_session.set(session)
        call_token = active_call_id.set(None)
        logging_scope = None
        server = None
        try:
            try:
                logging_scope = configure_run_logging(
                    session, ui=self.ui, logging_file=self.logging_file
                )
            except Exception as exc:
                logger.warning("Unable to initialize diagnostic logging: %s", exc)

            session.emit("run_started")
            if self.ui:
                try:
                    import webbrowser

                    from .diagnostics.server import DiagnosticServer

                    server = DiagnosticServer(session)
                    port = server.start()
                    dashboard_url = f"http://127.0.0.1:{port}"
                    logger.info("Diagnostics dashboard listening at %s", dashboard_url)
                    try:
                        if not webbrowser.open(dashboard_url):
                            logger.warning("Unable to open diagnostics dashboard in a browser")
                    except Exception as exc:
                        logger.warning("Unable to open diagnostics dashboard: %s", exc)
                except Exception as exc:
                    logger.warning("Unable to start diagnostics dashboard: %s", exc)
                    if server is not None:
                        try:
                            server.close()
                        except Exception:
                            pass
                    server = None
            return self._launch_loop()
        finally:
            try:
                session.finish()
            except Exception:
                logger.exception("Unable to finish diagnostic event session")
            if server is not None:
                try:
                    server.flush(timeout=0.3)
                except Exception:
                    pass
                try:
                    server.close(timeout=0.5)
                except Exception:
                    pass
            if logging_scope is not None:
                try:
                    logging_scope.close()
                except Exception:
                    logger.exception("Unable to close diagnostic logging handlers")
            active_call_id.reset(call_token)
            active_session.reset(session_token)

    def _launch_loop(self):
        self.loop = True
        turn = 0
        while self.loop:
            turn += 1
            logger.info("Starting turn %s", turn)
            input_list = self.get_input_list()
            response = self.client.responses.create(
                model="gpt-6-luna",
                tools=self.tool_schema,
                input=input_list,
            )

            if response.output_text:
                logger.warning("Model returned unexpected plain text: %r", response.output_text[:160])
                return (
                    "The AI did not follow instructions: it returned plain text instead "
                    "of invoking a tool."
                )

            fn_calls = [
                getattr(item, "name", getattr(item, "type", "unknown"))
                for item in response.output
            ]
            logger.info("Turn %s outputs count=%s items=%s", turn, len(response.output), fn_calls)

            for item in response.output:
                if getattr(item, "type", None) != "function_call":
                    logger.warning(
                        "Skipping non-function response item type=%s",
                        getattr(item, "type", None),
                    )
                    continue

                self._append_history(item)
                self.run_tool(
                    item.name, json.loads(item.arguments), item.call_id
                )

            if not self.loop:
                return self.history[-1]

    def _emit_snapshot_safely(self, session, phase, invocation_id, tool_name, error=None):
        try:
            session.emit_snapshot(phase, invocation_id, tool_name, self, error=error)
        except Exception as exc:
            try:
                session.emit(
                    "snapshot_error",
                    phase=phase,
                    call_id=invocation_id,
                    tool_name=tool_name,
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
            except Exception:
                logger.warning("Unable to record %s snapshot failure for tool %s", phase, tool_name)

    def run_tool(self, tool_name, tool_args, call_id):
        registered_names = {schema["name"] for schema in self.tool_schema}
        if tool_name not in registered_names:
            raise ValueError(f"Tool '{tool_name}' is not registered.")
        method = getattr(self, tool_name)
        if not callable(method):
            raise TypeError(f"Registered tool '{tool_name}' is not callable.")

        session = active_session.get()
        invocation_id = uuid.uuid4().hex
        call_token = active_call_id.set(invocation_id)
        error_message = None
        try:
            if session is not None:
                self._emit_snapshot_safely(session, "before_tool", invocation_id, tool_name)
            try:
                result = method(tool_args)
            except Exception as exc:
                try:
                    error_message = f"{type(exc).__name__}: {exc}"[:500]
                except Exception:
                    error_message = type(exc).__name__
                raise
            finally:
                if session is not None:
                    self._emit_snapshot_safely(
                        session, "after_tool", invocation_id, tool_name, error=error_message
                    )
        finally:
            active_call_id.reset(call_token)

        if not result:
            if tool_name == "goal_complete" and not self.loop:
                return
            raise ValueError(
                f"Tool '{tool_name}' must return a truthy result unless it is "
                "the terminating goal_complete tool."
            )

        self._append_history(
            {
                "type": "function_call_output",
                "call_id": call_id,
                "output": yaml.safe_dump(result),
            }
        )
