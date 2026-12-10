import logging

from .module import Module


logger = logging.getLogger(__name__)


class Documents(Module):
    tool_schema = [
        {
            "type": "function",
            "name": "create_document",
            "description": (
                "Create a new named document in working_memory to store drafted or finalized content—"
                "such as technical specs, research notes, outlines, checklists, or shopping lists. "
                "Write thorough, useful content tailored to the document's purpose rather than vague "
                "placeholders or empty stubs, and use a clear, unique title so it can be easily found "
                "and updated later."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Clear, unique document key in working_memory."},
                    "content": {"type": "string", "description": "Complete body of the document written clearly with no placeholders."},
                },
                "required": ["title", "content"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "edit_document",
            "description": (
                "Modify an existing document in working_memory by finding an exact text snippet and "
                "replacing it. Copy 'search' verbatim (matching exact casing, punctuation, spacing, "
                "and line breaks) with enough surrounding context so the right spot is matched cleanly."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Exact title of the existing document in working_memory."},
                    "search": {"type": "string", "description": "Exact existing substring to replace, with context sufficient to match uniquely."},
                    "replace": {"type": "string", "description": "New text to insert in place of 'search'."},
                },
                "required": ["title", "search", "replace"],
                "additionalProperties": False,
            },
        },
    ]
    system_prompt = [
        (
            "Use create_document(title, content) to store drafted or completed items in "
            "working_memory—whether you are writing code, research summaries, plans, notes, "
            "or lists—and use edit_document(title, search, replace) to revise, expand, "
            "reorganize, or update existing documents as new information comes in. When calling "
            "edit_document, copy 'search' verbatim (exact casing, punctuation, spacing, and "
            "line breaks) with enough surrounding context to match cleanly."
        ),
    ]

    def __init__(self):
        # Copy dict so separate instances don't share mutable state.
        self.state = {"working_memory": {}}

    def create_document(self, tool_args):
        title = tool_args.get("title")
        content = tool_args.get("content")
        self.state["working_memory"][title] = content
        lines = len(content.splitlines())
        chars = len(content)
        output = f"  [CREATE] '{title}' ({lines} lines, {chars} chars)"
        logger.info("%s", output)
        return output

    def edit_document(self, tool_args):
        title = tool_args.get("title")
        search = tool_args.get("search")
        replace = tool_args.get("replace")

        if title not in self.state["working_memory"]:
            logger.info("  [EDIT MISS] '%s' not found in working memory.", title)
            available = ", ".join(self.state["working_memory"].keys()) or "<none>"
            return (
                f"Edit failed: document '{title}' does not exist in working_memory. "
                f"Available documents: {available}."
            )

        if not isinstance(search, str) or search == "" or replace is None:
            return "Edit failed: 'search' must be a non-empty string and 'replace' must be provided."

        content = self.state["working_memory"][title]
        match_count = content.count(search)

        if match_count == 0:
            search_lines = len(search.splitlines())
            logger.info(
                "  [EDIT MISS] '%s' | matched=False | search=%sL/%sC -> replace=%sL/%sC",
                title, search_lines, len(search), len(replace.splitlines()), len(replace),
            )
            logger.info("    search_preview=%r", search[:90])
            return (
                f"Edit failed: no exact match for 'search' ({len(search)} chars) was found in "
                f"document '{title}'. No changes were made. Copy the exact text verbatim "
                f"(including whitespace, indentation, quotes, and newlines) from the document "
                f"and include enough surrounding context so it matches uniquely."
            )

        updated_content = content.replace(search, replace, 1)
        self.state["working_memory"][title] = updated_content

        matched = updated_content != content
        search_lines = len(search.splitlines())
        replace_lines = len(replace.splitlines())
        delta_chars = len(updated_content) - len(content)

        logger.info(
            "  [EDIT] '%s' | matched=%s (matches=%s, replaced=1) | search=%sL/%sC -> "
            "replace=%sL/%sC | delta=%+d chars | total=%sL/%sC",
            title, matched, match_count, search_lines, len(search), replace_lines,
            len(replace), delta_chars, len(updated_content.splitlines()), len(updated_content),
        )
        logger.info("    search_preview=%r", search[:90])
        logger.info("    replace_preview=%r", replace[:90])

        if match_count > 1:
            return (
                f"Document '{title}' updated (replaced 1 of {match_count} identical matches; "
                f"net change {delta_chars:+d} chars). Include more surrounding context in 'search' "
                f"if you want to target a specific occurrence."
            )

        return f"Document '{title}' updated in working memory (net change {delta_chars:+d} chars)."

    def get_document(self, name):
        """This is a user-only function, not for AI tool calls."""
        return self.state["working_memory"][name]
