from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from .module import Module


logger = logging.getLogger(__name__)


class FileSystem(Module):
    root_dir = "./workspace"
    ignored_dirs = {
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        "venv",
        "env",
        ".tox",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "egg-info",
    }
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
                "Write the working-memory document named by a relative workspace path. "
                "The document may be plain file content or may start with the exact "
                "matching workspace path on its first line; a matching path header is "
                "stripped before writing. Existing files inside the workspace may be overwritten."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative file path of the working-memory document to write.",
                    },
                },
                "required": ["path"],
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
            "Use read_file(path) to load a workspace file into working memory; it adds the "
            "workspace-relative path as the first line. When editing that document, preserve "
            "the path line. For a new document created directly in working memory, plain file "
            "content is valid; do not add a path line. write_file(path) accepts either form and "
            "strips a first line only when it exactly matches the requested workspace-relative "
            "path. The destination is selected by the write_file path and the working-memory "
            "document with that same key. Existing workspace files may be overwritten. "
            "If reading multiple files, read them in one batch rather than one function call at a time."
        ),
    ]

    def __init__(self, root_dir: str | os.PathLike[str] | None = None) -> None:
        target_root = root_dir if root_dir is not None else self.root_dir
        self.root_dir = str(Path(target_root).resolve())
        logger.info("Workspace initialized | outcome=success")

    def _is_hidden(self, name: str) -> bool:
        return name.startswith(".") and name not in {".", ".."}

    def _is_ignored_dir(self, name: str) -> bool:
        ignored = getattr(self, "ignored_dirs", FileSystem.ignored_dirs)
        return name in ignored or name.endswith(".egg-info")

    def _resolve_workspace_path(self, rel_path: Any) -> tuple[Path, Path]:
        configured_root = getattr(self, "root_dir", FileSystem.root_dir)
        root = Path(configured_root).resolve()
        root.mkdir(parents=True, exist_ok=True)

        if not isinstance(rel_path, str) or not rel_path.strip():
            raise ValueError("Path must be a non-empty string.")

        candidate = Path(rel_path.strip())
        if candidate.is_absolute():
            raise ValueError(
                f"Absolute paths are not allowed ('{rel_path}'). "
                "Provide a path relative to the workspace root."
            )

        target = (root / candidate).resolve()
        if not target.is_relative_to(root):
            raise ValueError(
                f"Path '{rel_path}' escapes the workspace directory ('{root}')."
            )

        return root, target

    def write_file(self, tool_args: dict[str, Any] | None = None) -> str:
        try:
            rel_path = (tool_args or {}).get("path")
            root, target = self._resolve_workspace_path(rel_path)
            if target == root:
                raise ValueError("A file path inside the workspace is required.")

            rel_display = str(target.relative_to(root))
            working_memory = self.state.get("working_memory", {})
            raw_content = working_memory[rel_display]
            if not isinstance(raw_content, str) or not raw_content:
                raise ValueError(
                    f"Working-memory document '{rel_display}' is empty or invalid."
                )

            lines = raw_content.splitlines(keepends=True)
            first_line = lines[0].rstrip("\r\n")
            # Files loaded by read_file carry a path header in working memory. Treat
            # it as metadata only when it exactly matches this document's destination;
            # otherwise the content may be ordinary Markdown (or other file content).
            body = "".join(lines[1:]) if first_line == rel_display else raw_content
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
            result = f"Wrote workspace file: {rel_display}."
        except Exception as exc:
            logger.error(
                "Workspace file write failed | operation=write, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            raise

        logger.info(
            "Workspace file written | operation=write, outcome=success, char_count=%d",
            len(body),
        )
        return result

    def read_file(self, tool_args: dict[str, Any] | None = None) -> str:
        rel_path = (tool_args or {}).get("path")
        logger.debug("Workspace file read started | operation=read")

        try:
            root, target = self._resolve_workspace_path(rel_path)
            if not target.exists():
                logger.warning(
                    "Workspace file read skipped | operation=read, outcome=not_found"
                )
                return f"Read failed: file '{rel_path}' does not exist in workspace."
            if target.is_dir():
                msg = f"Read failed: '{rel_path}' is a directory, not a file."
                logger.warning(
                    "Workspace file read skipped | operation=read, outcome=not_file"
                )
                return msg

            content = target.read_text(encoding="utf-8")
            rel_display = str(target.relative_to(root))
            doc_content = f"{rel_display}\n{content}"
            self.create_document({"title": rel_display, "content": doc_content})
        except Exception as exc:
            logger.warning(
                "Workspace file read failed | operation=read, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            return f"Read failed: {exc}"

        result = f"Loaded '{rel_display}' into working memory document '{rel_display}'."
        logger.info(
            "Workspace file read | operation=read, outcome=success, char_count=%d",
            len(content),
        )
        return result

    def list_files(self, tool_args: dict[str, Any] | None = None) -> str:
        configured_root = getattr(self, "root_dir", FileSystem.root_dir)
        logger.debug("Workspace listing started | operation=list")

        try:
            _, target = self._resolve_workspace_path(".")
            if not target.exists() or not target.is_dir():
                result = "Workspace directory is empty."
                logger.info(
                    "Workspace listed | operation=list, outcome=success, directory_count=0, file_count=0"
                )
                return result

            dir_count = 0
            file_count = 0
            lines: list[str] = ["."]

            def walk_dir(current_dir: Path, prefix: str) -> None:
                nonlocal dir_count, file_count

                try:
                    children = [
                        entry
                        for entry in current_dir.iterdir()
                        if not self._is_hidden(entry.name)
                    ]
                except OSError:
                    return

                # Sort case-insensitively with directories/files in deterministic order
                children.sort(key=lambda p: p.name.lower())

                total = len(children)
                for idx, entry in enumerate(children):
                    is_last = idx == total - 1
                    connector = "└── " if is_last else "├── "
                    next_prefix = prefix + ("    " if is_last else "│   ")

                    # Symlinks are visible as entries but are never followed,
                    # including links whose targets remain inside the workspace.
                    try:
                        is_symlink = entry.is_symlink()
                    except OSError:
                        is_symlink = False

                    if is_symlink:
                        file_count += 1
                        lines.append(f"{prefix}{connector}{entry.name}")
                        continue

                    is_dir = False
                    try:
                        is_dir = entry.is_dir()
                    except OSError:
                        is_dir = False

                    if is_dir:
                        dir_count += 1
                        lines.append(f"{prefix}{connector}{entry.name}")
                        if not self._is_ignored_dir(entry.name):
                            walk_dir(entry, next_prefix)
                    else:
                        file_count += 1
                        lines.append(f"{prefix}{connector}{entry.name}")

            walk_dir(target, "")

            if dir_count == 0 and file_count == 0:
                result = "Workspace directory is empty."
                logger.info(
                    "Workspace listed | operation=list, outcome=success, directory_count=0, file_count=0"
                )
                return result

            dir_word = "directory" if dir_count == 1 else "directories"
            file_word = "file" if file_count == 1 else "files"
            lines.append(f"\n{dir_count} {dir_word}, {file_count} {file_word}")

            result = "\n".join(lines)
            logger.info(
                "Workspace listed | operation=list, outcome=success, directory_count=%d, file_count=%d",
                dir_count, file_count,
            )
            return result
        except Exception as exc:
            logger.warning(
                "Workspace listing failed | operation=list, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            return f"List failed: {exc}"
