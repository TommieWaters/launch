from openai import OpenAI
import yaml
import json


class Probe:
    def __init__(self, api_key, protocol) -> None:
        self.client = OpenAI(api_key=api_key)
        self.state = {}
        self.protocol = protocol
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

    def _append_history(self, item):
        self.history.append(item)
        if len(self.history) > self.history_limit:
            del self.history[:-self.history_limit]

    def add_modules(self, modules):
        for x in modules:
            x.apply_to(self)

    def get_input_list(self):
        doc_summary = {
            k: f"{len(v.splitlines())}L/{len(v)}C"
            for k, v in self.state["working_memory"].items()
        }
        print(
            f"\n[STATE] docs={doc_summary} | cot_entries={len(self.state["chain_of_thoughts"])} | history_items={len(self.history)}"
        )
        input = [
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
        input.extend(self.history)
        return input

    def terminate(self):
        print("\n[TERMINATE] Terminating probe execution.")
        self.loop = False

    def launch(self):
        self.loop = True
        turn = 0
        while self.loop:
            turn += 1
            print(f"\n=== TURN {turn} ===")
            input_list = self.get_input_list()
            response = self.client.responses.create(
                model="gpt-6-luna",
                tools=self.tool_schema,
                input=input_list,
            )

            if response.output_text:
                print(f"  [TEXT] {response.output_text!r:.160}")
                return
            else:
                fn_calls = [
                    getattr(item, "name", getattr(item, "type", "unknown"))
                    for item in response.output
                ]
                print(
                    f"  [TURN {turn} OUTPUTS] count={len(response.output)} items={fn_calls}"
                )

                for item in response.output:
                    try:
                        self._append_history(item)
                        self.run_tool(
                            item.name, json.loads(item.arguments), item.call_id
                        )
                    except Exception as e:
                        print(
                            f"  [ITEM SKIP/ERR] type={getattr(item, 'type', None)} err={e}"
                        )

                if not self.loop:
                    return self.history[-1]

    def run_tool(self, tool_name, tool_args, call_id):
        registered_names = {schema["name"] for schema in self.tool_schema}
        if tool_name not in registered_names:
            raise ValueError(f"Tool '{tool_name}' is not registered.")
        method = getattr(self, tool_name)
        if not callable(method):
            raise TypeError(f"Registered tool '{tool_name}' is not callable.")
        result = method(tool_args)
        if result:
            self._append_history(
                {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": yaml.safe_dump(result),
                }
            )
