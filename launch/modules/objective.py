import yaml
from .module import Module


class Objective(Module):
    tool_schema = [
        {
            "type": "function",
            "name": "create_objective",
            "description": (
                """creates an objective to keep track of the tasks that need to be done"""
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": ("""the name of the objective"""),
                    },
                    "objective": {
                        "type": "string",
                        "description": (
                            """A yaml string containing the objective. an objective is made up of key value pairs where each key is a property of an objective
                            and the value is a discription of that property. objective are flexible in what keys they can have you can edit value with the edit_objective
                            function"""
                        ),
                    },
                },
                "required": ["name", "objective"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "edit_objective",
            "description": (
                """allows for editing objective values to update progress on objective"""
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": ("""the name of the objective"""),
                    },
                    "property": {
                        "type": "string",
                        "description": ("""the property that is going to be edited"""),
                    },
                    "value": {
                        "type": "string",
                        "description": "the new value of the property",
                    },
                },
                "required": ["name", "property", "value"],
                "additionalProperties": False,
            },
        },
    ]
    system_prompt = [
        """use the create objective function to keep track of tasks that need to be done. use the edit objective function to edit those as progress is made"""
    ]

    def __init__(self):
        # Copy dict so separate instances don't share mutable state
        self.state = {"objectives": {}}

    def _parse_dict_or_yaml(self, value):
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            return yaml.safe_load(value)
        raise TypeError(f"Expected a dict or YAML string, got {type(value).__name__}")

    def create_objective(self, tool_args):
        name = tool_args.get("name")
        objective = tool_args.get("objective")
        self.state["objectives"][name] = self._parse_dict_or_yaml(objective)
        print("[CREATE OBJECTIVE", name, objective)
        return "[CREATE OBJECTIVE]"

    def edit_objective(self, tool_args):
        name = tool_args.get("name")
        property = tool_args.get("property")
        value = tool_args.get("value")
        self.state["objectives"][name][property] = value
        print("[EDIT OBJECTIVE", name, property, value)
        return "[EDIT OBJECTIVE]"
