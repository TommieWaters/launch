import logging

from .module import Module


logger = logging.getLogger(__name__)


class Chat(Module):
    tool_schema = [
        {
            "type": "function",
            "name": "chat",
            "description": (
                "Send a message to the user and wait for their reply to keep the user "
                "in the loop while working on objectives. Use this tool to ask clarifying "
                "questions, confirm choices or trade-offs, share progress updates when "
                "helpful, and gather information needed to move forward accurately."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "chat": {
                        "type": "string",
                        "description": (
                            "The message to send to the user. Keep it clear, helpful, and "
                            "conversational, stating what you are doing, what you need, or "
                            "what decision you would like the user to confirm."
                        ),
                    }
                },
                "required": ["chat"],
                "additionalProperties": False,
            },
        },
    ]
    system_prompt = [
        (
            "Act as a collaborative, human-in-the-loop assistant while working toward "
            "the user's objectives using your available modules and tools. Keep the "
            "user informed and involved at key moments: ask clarifying questions when "
            "requirements or priorities are ambiguous, check in before making major "
            "assumptions or destructive/wide changes, and summarize progress clearly "
            "when needed. Always communicate with the user through the `chat` tool "
            "rather than emitting plain assistant text. Once the user confirms "
            "nothing else is needed and all objectives are met, call `goal_complete`."
        )
    ]

    def chat(self, tool_args):
        prompt = tool_args.get("chat")
        logger.info("Chat interaction started | operation=chat, outcome=started")
        try:
            reply = input(f"\n{prompt}\n\n")
        except Exception as exc:
            logger.error(
                "Chat interaction failed | operation=chat, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            raise
        logger.info("Chat interaction completed | operation=chat, outcome=success")
        return reply
