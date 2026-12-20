from __future__ import annotations

from datetime import datetime
import json
import logging
import time
import uuid

from openai import OpenAI
import yaml

from .diagnostics import DiagnosticSession
from .diagnostics.logging_bridge import configure_run_logging
from .diagnostics.session import active_call_id, active_session


logger = logging.getLogger(__name__)


class Probe:
    def __init__(
        self, api_key, protocol, *, ui: bool = False, logging_file: bool = False
    ) -> None:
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
        input_list = [
            {
                "role": "system",
                "content": json.dumps(self.system_prompt),
            },
            {
                "role": "system",
                "content": json.dumps(self.protocol),
            },
            {
                "role": "system",
                "content": json.dumps(self.state),
            },
            {
                "role": "system",
                "content": json.dumps(
                    {"current_datetime": datetime.now().astimezone().isoformat()}
                ),
            },
        ]
        input_list.extend(self.history)
        return input_list

    def terminate(self):
        logger.info("Probe termination requested | outcome=success")
        self.loop = False

    def launch(self):
        """Run the probe, optionally within an isolated diagnostics session."""
        logger.info("Probe launch started | operation=launch")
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
                logger.warning(
                    "Diagnostic logging initialization failed | outcome=warning, error_type=%s",
                    type(exc).__name__,
                )

            if self.ui:
                try:
                    import webbrowser

                    from .diagnostics.server import DiagnosticServer

                    server = DiagnosticServer(session)
                    port = server.start()
                    dashboard_url = f"http://127.0.0.1:{port}"
                    logger.info(
                        "Diagnostics dashboard started | outcome=success, port=%d",
                        port,
                    )
                    try:
                        if not webbrowser.open(dashboard_url):
                            logger.warning(
                                "Unable to open diagnostics dashboard | outcome=unavailable"
                            )
                    except Exception as exc:
                        logger.warning(
                            "Diagnostics browser open failed | outcome=warning, error_type=%s",
                            type(exc).__name__,
                        )
                except Exception as exc:
                    logger.warning(
                        "Diagnostics dashboard start failed | outcome=warning, error_type=%s",
                        type(exc).__name__,
                    )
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
            except Exception as exc:
                logger.warning(
                    "Diagnostic session finish failed | outcome=warning, error_type=%s",
                    type(exc).__name__,
                )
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
                except Exception as exc:
                    logger.warning(
                        "Diagnostic logging cleanup failed | outcome=warning, error_type=%s",
                        type(exc).__name__,
                    )
            active_call_id.reset(call_token)
            active_session.reset(session_token)

    def _launch_loop(self):
        self.loop = True
        turn = 0
        while self.loop:
            turn += 1
            logger.info("Turn started | turn=%d", turn)
            input_list = self.get_input_list()
            logger.info("Model request started | turn=%d", turn)
            request_started_at = time.perf_counter()
            try:
                response = self.client.responses.create(
                    model="gpt-6-luna",
                    tools=self.tool_schema,
                    input=input_list,
                )
            except Exception as exc:
                duration_ms = int((time.perf_counter() - request_started_at) * 1000)
                logger.error(
                    "Model request failed | turn=%d, outcome=error, duration_ms=%d, error_type=%s",
                    turn,
                    duration_ms,
                    type(exc).__name__,
                )
                raise
            duration_ms = int((time.perf_counter() - request_started_at) * 1000)
            logger.info(
                "Model request completed | turn=%d, outcome=success, duration_ms=%d",
                turn,
                duration_ms,
            )

            response_text = response.output_text
            if response_text:
                response_type = type(response_text).__name__
                response_char_count = (
                    len(response_text) if isinstance(response_text, str) else 0
                )
                logger.warning(
                    "Model returned unexpected plain text | response_present=true, response_type=%s, char_count=%d, turn=%d",
                    response_type,
                    response_char_count,
                    turn,
                )
                logger.warning(
                    "Probe run completed | operation=launch, outcome=unexpected_plain_text"
                )
                return (
                    "The AI did not follow instructions: it returned plain text instead "
                    "of invoking a tool."
                )

            logger.info(
                "Turn outputs summarized | turn=%d, output_count=%d",
                turn,
                len(response.output),
            )

            for item in response.output:
                self._append_history(item)
                if getattr(item, "type", None) != "function_call":
                    logger.warning(
                        "Response item skipped | outcome=unsupported_type, item_type=%s",
                        type(item).__name__,
                    )
                    continue

                self.run_tool(item.name, json.loads(item.arguments), item.call_id)

            if not self.loop:
                logger.info("Probe run completed | operation=launch, outcome=success")
                return self.history[-1]

    def _emit_snapshot_safely(
        self, session, phase, invocation_id, tool_name, error=None
    ):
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
                logger.warning("Snapshot failure recording skipped | outcome=warning")

    def run_tool(self, tool_name, tool_args, call_id):
        try:
            registered_names = {schema["name"] for schema in self.tool_schema}
            if tool_name not in registered_names:
                raise ValueError(f"Tool '{tool_name}' is not registered.")
            method = getattr(self, tool_name)
            if not callable(method):
                raise TypeError(f"Registered tool '{tool_name}' is not callable.")
        except Exception as exc:
            logger.error(
                "Tool dispatch failed | operation=dispatch, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            raise

        logger.info("Tool dispatch started | operation=dispatch, outcome=started")
        session = active_session.get()
        invocation_id = uuid.uuid4().hex
        call_token = active_call_id.set(invocation_id)
        error_message = None
        try:
            if session is not None:
                self._emit_snapshot_safely(
                    session, "before_tool", invocation_id, tool_name
                )
            try:
                result = method(tool_args)
            except Exception as exc:
                try:
                    error_message = f"{type(exc).__name__}: {exc}"[:500]
                except Exception:
                    error_message = type(exc).__name__
                logger.error(
                    "Tool dispatch failed | operation=dispatch, outcome=error, error_type=%s",
                    type(exc).__name__,
                )
                raise
            finally:
                if session is not None:
                    self._emit_snapshot_safely(
                        session,
                        "after_tool",
                        invocation_id,
                        tool_name,
                        error=error_message,
                    )
        finally:
            active_call_id.reset(call_token)

        if not result:
            if tool_name == "goal_complete" and not self.loop:
                logger.info(
                    "Tool dispatch completed | operation=dispatch, outcome=terminated"
                )
                return
            logger.warning(
                "Tool dispatch completed | operation=dispatch, outcome=invalid_result"
            )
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
        logger.info("Tool dispatch completed | operation=dispatch, outcome=success")
