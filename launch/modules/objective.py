import logging

import yaml
from .module import Module


logger = logging.getLogger(__name__)


class Objective(Module):
    tool_schema = [
        {
            "type": "function",
            "name": "create_objective",
            "description": "creates an objective to keep track of the tasks that need to be done",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "the name of the objective"},
                    "objective": {
                        "type": "string",
                        "description": (
                            "A yaml string containing the objective. An objective is made up of key value pairs "
                            "where each key is a property of an objective and the value is a description of that "
                            "property. Objectives are flexible and can be edited with edit_objective."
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
            "description": "allows for editing objective values to update progress on an objective",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "the name of the objective"},
                    "property": {"type": "string", "description": "the property to edit"},
                    "value": {"type": "string", "description": "the new property value"},
                },
                "required": ["name", "property", "value"],
                "additionalProperties": False,
            },
        },
    ]
    system_prompt = [
        "Use create_objective to track tasks and edit_objective to update their properties as progress is made."
    ]

    def __init__(self):
        # Copy dict so separate instances don't share mutable state.
        self.state = {"objectives": {}}

    def _parse_dict_or_yaml(self, value):
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            return yaml.safe_load(value)
        raise TypeError(f"Expected a dict or YAML string, got {type(value).__name__}")

    def create_objective(self, tool_args):
        try:
            name = tool_args.get("name")
            objective = tool_args.get("objective")
            parsed_objective = self._parse_dict_or_yaml(objective)
            self.state["objectives"][name] = parsed_objective
        except Exception as exc:
            logger.error(
                "Objective creation failed | operation=create, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            raise
        logger.info(
            "Objective created | operation=create, outcome=success, value_type=%s",
            type(parsed_objective).__name__,
        )
        return "[CREATE OBJECTIVE]"

    def edit_objective(self, tool_args):
        try:
            name = tool_args.get("name")
            property = tool_args.get("property")
            value = tool_args.get("value")
            self.state["objectives"][name][property] = value
        except Exception as exc:
            logger.error(
                "Objective edit failed | operation=edit, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            raise
        logger.info(
            "Objective edited | operation=edit, outcome=success, value_type=%s",
            type(value).__name__,
        )
        return "[EDIT OBJECTIVE]"
