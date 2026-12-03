from openai import OpenAI
import yaml
import json


class Probe:
    def __init__(self, api_key, protocol) -> None:
        self.client = OpenAI(api_key=api_key)
        self.state = {}
        self.protocol = protocol
        self.objectives = []
        self.system_prompt = [
            (
                "Work through your assigned objectives step by step using your registered tools and "
                "available capabilities. Check your work, verify accuracy and completeness, and do not "
                "leave unfinished placeholders or unaddressed requirements behind. Call goal_complete "
                "only when all assigned objectives have been thoroughly fulfilled.",
            ),
        ]
        self.tool_schema = [
            {
                "type": "function",
                "name": "goal_complete",
                "description": (
                    "Call ONLY when all assigned objectives are genuinely finished—meaning requested "
                    "work is complete, relevant information or deliverables are captured cleanly, "
                    "and no obvious gaps, errors, or unfinished placeholders remain. Do not call "
                    "while work is still in progress or blocked on missing information."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "is_done": {
                            "type": "string",
                            "description": (
                                "Clear final summary of what was accomplished, key results or documents "
                                "produced, important decisions made, and confirmation that all requested "
                                "items were addressed."
                            ),
                        }
                    },
                    "required": ["is_done"],
                    "additionalProperties": False,
                },
            },
        ]
        self.history = []
        self.loop = True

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
                "content": yaml.safe_dump(self.objectives, sort_keys=False),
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

    def goal_complete(self, tool_args):
        print(f"\n[GOAL COMPLETE] {tool_args.get('is_done')}")
        print(
            f"\n[GOAL COMPLETE] Finished in {len(self.state["chain_of_thoughts"])} thoughts across {len(self.state["working_memory"])} doc(s)."
        )
        self.terminate()
        return {
            "is_done": tool_args.get("is_done"),
        }

    def terminate(self):
        print("\n[TERMINATE] Terminating probe execution.")
        self.loop = False

    def ignite(self, objectives):
        self.objectives += objectives
        turn = 0
        self.loop = True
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
                        self.history.append(item)
                        self.run_tool(
                            item.name, json.loads(item.arguments), item.call_id
                        )
                    except Exception as e:
                        print(
                            f"  [ITEM SKIP/ERR] type={getattr(item, 'type', None)} err={e}"
                        )

                if not self.loop:
                    return yaml.safe_load(self.history[-1]["output"])

    def run_tool(self, tool_name, tool_args, call_id):
        method = getattr(self, tool_name)
        result = method(tool_args)
        self.history.append(
            {
                "type": "function_call_output",
                "call_id": call_id,
                "output": yaml.safe_dump(result),
            }
        )
