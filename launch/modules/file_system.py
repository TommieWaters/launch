from pathlib import Path
from .module import Module


class FileSystem(Module):
    root_dir = "./workspace"
    tool_schema = [
        {
            "type": "function",
            "name": "list_files",
            "description": (
                "Recursively list all files and folders inside the workspace directory "
                "in a tree-like structure."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "write_file",
            "description": (
                "Scan documents in working memory and save any document whose first line "
                "is a valid relative workspace path to that path on disk (stripping the "
                "first line). Documents whose first line is not a valid path are skipped."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "read_file",
            "description": (
                "Read an existing file from the workspace and load it into working memory "
                "as a document with its relative path as the first line."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": (
                            "Relative file path inside the workspace folder to read "
                            "(for example, 'app.py' or 'data/config.json')."
                        ),
                    },
                },
                "required": ["path"],
                "additionalProperties": False,
            },
        },
    ]
    system_prompt = [
        (
            "Use list_files() to see the files and folders in the workspace. "
            "Use read_file(path) to load a workspace file into working memory with its "
            "path on the first line so you can edit it and save it back. "
            "Use write_file() with no arguments to save working-memory documents whose "
            "first line is a valid relative path (the first line is stripped when written). "
            "Documents without a valid path on line one stay in working memory and are skipped."
        ),
    ]

    def __init__(self, root_dir=None):
        target_root = root_dir if root_dir is not None else FileSystem.root_dir
        self.root_dir = str(Path(target_root).resolve())
        print(f"  [FS INIT] root_dir={self.root_dir}")

    def _resolve_workspace_path(self, rel_path):
        configured_root = getattr(self, "root_dir", FileSystem.root_dir)
        root = Path(configured_root).resolve()
        root.mkdir(parents=True, exist_ok=True)

        if not isinstance(rel_path, str) or not rel_path.strip():
            raise ValueError("Path must be a non-empty string.")

        candidate = Path(rel_path.strip())
        if candidate.is_absolute():
            raise ValueError(
                f"Absolute paths are not allowed ('{rel_path}'). Provide a path relative to the workspace root."
            )

        target = (root / candidate).resolve()
        if target != root and root not in target.parents:
            raise ValueError(
                f"Path '{rel_path}' escapes the workspace directory ('{root}')."
            )

        return root, target

    def write_file(self, tool_args=None):
        working_memory = self.state.get("working_memory", {})
        print(f"  [WRITE START] docs in working_memory: {list(working_memory.keys())}")
        written = []

        for doc_name, raw_content in working_memory.items():
            if not isinstance(raw_content, str) or not raw_content:
                print(f"  [WRITE SKIP] '{doc_name}': empty or non-string content")
                continue

            lines = raw_content.splitlines(keepends=True)
            first_line = lines[0].rstrip("\r\n")

            try:
                root, target = self._resolve_workspace_path(first_line)
                if target == root:
                    print(
                        f"  [WRITE SKIP] '{doc_name}': first line '{first_line}' resolves to workspace root"
                    )
                    continue
            except Exception as e:
                print(
                    f"  [WRITE SKIP] '{doc_name}': first line '{first_line}' not a valid path ({e})"
                )
                continue

            body = "".join(lines[1:])
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(body, encoding="utf-8")
            except Exception as e:
                msg = f"  [WRITE ERR] {first_line}: {e}"
                print(msg)
                continue

            rel_display = str(target.relative_to(root))
            written.append(rel_display)
            print(f"  [WRITE] '{doc_name}' -> '{rel_display}' ({len(body)} chars)")

        if not written:
            result = "No working-memory documents had a valid workspace path on the first line."
            print(f"  [WRITE DONE] {result}")
            return result
        result = f"Wrote workspace files: {', '.join(written)}."
        print(f"  [WRITE DONE] {result}")
        return result

    def read_file(self, tool_args):
        rel_path = tool_args.get("path")
        print(f"  [READ START] path='{rel_path}'")

        try:
            root, target = self._resolve_workspace_path(rel_path)
            if not target.exists():
                msg = f"  [READ MISS] '{rel_path}' not found."
                print(msg)
                return f"Read failed: file '{rel_path}' does not exist in workspace."
            if target.is_dir():
                msg = f"Read failed: '{rel_path}' is a directory, not a file."
                print(f"  [READ ERR] {msg}")
                return msg

            content = target.read_text(encoding="utf-8")
            rel_display = str(target.relative_to(root))
            doc_content = f"{rel_display}\n{content}"
            self.create_document({"title": target.name, "content": doc_content})
        except Exception as e:
            msg = f"  [READ ERR] {rel_path}: {e}"
            print(msg)
            return f"Read failed: {e}"

        result = f"Loaded '{rel_display}' into working memory document '{target.name}'."
        print(f"  [READ DONE] {result}")
        return result

    def list_files(self, tool_args=None):
        configured_root = getattr(self, "root_dir", FileSystem.root_dir)
        print(f"  [LIST START] root_dir='{configured_root}'")
        try:
            root, target = self._resolve_workspace_path(".")
            if not target.exists():
                result = "Workspace directory is empty."
                print(f"  [LIST DONE] {result}")
                return result

            entries = sorted(
                target.rglob("*"),
                key=lambda p: p.relative_to(root).parts,
            )
            if not entries:
                result = "Workspace directory is empty."
                print(f"  [LIST DONE] {result}")
                return result

            lines = []
            for entry in entries:
                parts = entry.relative_to(root).parts
                indent = "  " * (len(parts) - 1)
                suffix = "/" if entry.is_dir() else ""
                lines.append(f"{indent}{parts[-1]}{suffix}")

            result = "\n".join(lines)
            print(f"  [LIST DONE] ({len(lines)} entries)\n{result}")
            return result
        except Exception as e:
            msg = f"  [LIST ERR] {e}"
            print(msg)
            return f"List failed: {e}"
