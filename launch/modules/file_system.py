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
                "Write the working-memory document whose explicit path metadata matches "
                "this relative workspace path. Document content is written exactly as stored; "
                "existing files inside the workspace may be overwritten."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative workspace path used to select a document by its explicit path metadata and as the write destination.",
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
                "Read an existing file from the workspace and load its exact contents as a "
                "document, recording the relative workspace path as separate metadata."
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
            "Use list_files() to see the files and folders in the workspace. read_file(path) "
            "stores the file's exact contents and records its relative workspace path separately "
            "as the document's path metadata. write_file(path) selects the unique working-memory "
            "document whose explicit path metadata matches path and writes its content unchanged; "
            "documents without path metadata cannot be written. Paths must be relative and remain "
            "inside the workspace. Existing workspace files may be overwritten. If reading multiple "
            "files, read them in one batch rather than one function call at a time."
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
            documents = self.state.get("working_memory", [])
            matches = [
                document
                for document in documents
                if isinstance(document, dict) and document.get("path") == rel_display
            ]
            if not matches:
                raise ValueError(
                    f"No working-memory document has the explicit path '{rel_display}'. "
                    "Assign a path when creating the document before writing it."
                )
            if len(matches) > 1:
                raise ValueError(
                    f"Multiple working-memory documents have the path '{rel_display}'; "
                    "the destination is ambiguous."
                )

            content = matches[0].get("contents")
            if not isinstance(content, str):
                raise TypeError(
                    f"Working-memory document at '{rel_display}' has invalid content."
                )

            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            result = f"Wrote workspace file: {rel_display}."
        except Exception as exc:
            logger.error(
                "Workspace file write failed | operation=write, outcome=error, error_type=%s",
                type(exc).__name__,
            )
            raise

        logger.info(
            "Workspace file written | operation=write, outcome=success, char_count=%d",
            len(content),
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
            self.create_document(
                {"title": rel_display, "content": content, "path": rel_display}
            )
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
