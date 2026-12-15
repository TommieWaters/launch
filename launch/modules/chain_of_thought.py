import logging

from .module import Module


logger = logging.getLogger(__name__)


class ChainOfThought(Module):
    tool_schema = [
        {
            "type": "function",
            "name": "add_to_chain_of_thoughts",
            "description": (
                "Capture deliberate, structured reasoning before or after major actions so the probe "
                "maintains continuity across turns. Use it to lock in architectural choices, state "
                "assumptions, map cross-file or cross-module dependencies, expose edge cases, and "
                "verify invariants before committing to code or documents—turning scattered trial-and-error "
                "into a clear, auditable trail."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "thought": {
                        "type": "string",
                        "description": (
                            "Concise structured reasoning (plain text or YAML) covering: what is being "
                            "decided or checked, key assumptions/dependencies, edge cases or risks, and "
                            "the concrete next step or verification rule."
                        ),
                    }
                },
                "required": ["thought"],
                "additionalProperties": False,
            },
        }
    ]
    system_prompt = [
        (
            "Call add_to_chain_of_thoughts(thought) before or after major actions—such as creating "
            "or editing documents, changing state, or taking a new turn—to keep reasoning deliberate "
            "and traceable across steps. Use it to state what is being decided or checked, list key "
            "assumptions/dependencies, surface edge cases or failure modes before they happen, and "
            "record the concrete next step or check. Write clean, compact YAML (or concise key-value "
            "lines) rather than rambling prose, and keep entries focused on real decisions or verification."
        )
    ]

    def __init__(self):
        # Copy dict so separate instances don't share mutable state.
        self.state = {"chain_of_thoughts": []}

    def add_to_chain_of_thoughts(self, thought):
        thoughts = self.state["chain_of_thoughts"]
        thoughts.append(thought)
        if len(thoughts) > 100:
            del thoughts[:-100]
        output = f"Chain of thoughts updated: {thought}"
        logger.info(
            "Thought appended | outcome=success, entry_count=%d, entry_limit=%d",
            len(thoughts), 100,
        )
        return output
