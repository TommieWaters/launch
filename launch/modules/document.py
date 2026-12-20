import logging

from .module import Module


logger = logging.getLogger(__name__)


class Documents(Module):
    tool_schema = [
        {
            "type": "function",
            "name": "create_document",
            "description": (
                "Create a named document in working_memory. The title is the document's "
                "identity, content is its body, and optional path is separate filesystem "
                "metadata used by FileSystem."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Clear, unique document name."},
                    "content": {"type": "string", "description": "Complete document body; do not include a synthetic path header."},
                    "path": {
                        "type": ["string", "null"],
                        "description": "Optional relative workspace path for filesystem reads/writes; null means no assigned path.",
                    },
                },
                "required": ["title", "content"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "edit_document",
            "description": (
                "Modify an existing document's content by finding an exact text snippet "
                "and replacing it. Path metadata is preserved. Copy 'search' verbatim "
                "with enough surrounding context so the right spot is matched cleanly."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Exact name of the existing document."},
                    "search": {"type": "string", "description": "Exact existing substring to replace, with context sufficient to match uniquely."},
                    "replace": {"type": "string", "description": "New content to insert in place of 'search'."},
                },
                "required": ["title", "search", "replace"],
                "additionalProperties": False,
            },
        },
    ]
    system_prompt = [
        (
            "Use create_document(title, content, path?) to store a document. Each "
            "working_memory entry has a name, contents, and optional path; the name is "
            "the document identity and path is filesystem metadata, not part of content. "
            "Set path to a relative workspace path when the document should be written "
            "by FileSystem. edit_document(title, search, replace) edits only content "
            "and preserves path metadata. Copy 'search' verbatim (including whitespace "
            "and line breaks) with enough context to match cleanly."
        ),
    ]

    def __init__(self):
        # Each entry is a document record: {name, contents, path}; path may be None.
        self.state = {"working_memory": []}

    def _find_document(self, name):
        return next(
            (document for document in self.state["working_memory"] if document["name"] == name),
            None,
        )

    def create_document(self, tool_args):
        title = tool_args.get("title")
        content = tool_args.get("content")
        if not isinstance(title, str) or not title:
            raise ValueError("Document title must be a non-empty string.")
        if not isinstance(content, str):
            raise TypeError("Document content must be a string.")
        if "path" in tool_args:
            path = tool_args["path"]
            if path is not None and (not isinstance(path, str) or not path.strip()):
                raise ValueError("Document path must be a non-empty string or null.")
        else:
            path = None

        document = self._find_document(title)
        if document is None:
            document = {"name": title, "contents": content, "path": path}
            self.state["working_memory"].append(document)
        else:
            document["contents"] = content
            # Omitting path while updating preserves existing location metadata;
            # passing null explicitly clears it.
            if "path" in tool_args:
                document["path"] = path

        lines = len(content.splitlines())
        chars = len(content)
        output = f"  [CREATE] '{title}' ({lines} lines, {chars} chars)"
        logger.info(
            "Document created | operation=create, outcome=success, line_count=%d, char_count=%d",
            lines, chars,
        )
        return output

    def edit_document(self, tool_args):
        title = tool_args.get("title")
        search = tool_args.get("search")
        replacement = tool_args.get("replace")
        document = self._find_document(title)

        if document is None:
            logger.warning("Document edit skipped | operation=edit, outcome=not_found")
            available = ", ".join(item["name"] for item in self.state["working_memory"]) or "<none>"
            return (
                f"Edit failed: document '{title}' does not exist in working_memory. "
                f"Available documents: {available}."
            )

        if not isinstance(search, str) or search == "" or not isinstance(replacement, str):
            logger.warning("Document edit skipped | operation=edit, outcome=invalid_input")
            return "Edit failed: 'search' must be a non-empty string and 'replace' must be provided as a string."

        content = document["contents"]
        match_count = content.count(search)

        if match_count == 0:
            logger.info(
                "Document edit skipped | operation=edit, outcome=no_match, search_char_count=%d, replace_char_count=%d",
                len(search), len(replacement),
            )
            return (
                f"Edit failed: no exact match for 'search' ({len(search)} chars) was found in "
                f"document '{title}'. No changes were made. Copy the exact text verbatim "
                f"(including whitespace, indentation, quotes, and newlines) from the document "
                f"and include enough surrounding context so it matches uniquely."
            )

        updated_content = content.replace(search, replacement, 1)
        document["contents"] = updated_content
        delta_chars = len(updated_content) - len(content)

        logger.info(
            "Document edited | operation=edit, outcome=success, match_count=%d, replaced_count=1, search_char_count=%d, replace_char_count=%d, delta_char_count=%d, total_char_count=%d",
            match_count, len(search), len(replacement), delta_chars, len(updated_content),
        )

        if match_count > 1:
            return (
                f"Document '{title}' updated (replaced 1 of {match_count} identical matches; "
                f"net change {delta_chars:+d} chars). Include more surrounding context in 'search' "
                f"if you want to target a specific occurrence."
            )

        return f"Document '{title}' updated in working memory (net change {delta_chars:+d} chars)."

    def get_document(self, name):
        """Return a document's content for host scripts (legacy behavior)."""
        document = self._find_document(name)
        if document is None:
            raise KeyError(name)
        return document["contents"]
