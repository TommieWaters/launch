import logging

from .module import Module


logger = logging.getLogger(__name__)


class Goal_complete(Module):
    tool_schema = [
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
                    "summary": {
                        "type": "string",
                        "description": (
                            "Clear final summary of what was accomplished, key results or documents "
                            "produced, important decisions made, and confirmation that all requested "
                            "items were addressed."
                        ),
                    }
                },
                "required": ["summary"],
                "additionalProperties": False,
            },
        },
    ]
    system_prompt = [
        """Call goal_complete only when all assigned objectives have been thoroughly fulfilled."""
    ]

    def goal_complete(self, tool_args):
        self.terminate()
        logger.info("Goal completion requested | outcome=success")
        return
