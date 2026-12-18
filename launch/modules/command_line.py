from __future__ import annotations

import logging
import math
import os
import re
import signal
import subprocess
import threading
from numbers import Real
from pathlib import Path, PureWindowsPath
from typing import Any, Callable

from .module import Module


logger = logging.getLogger(__name__)
_OUTPUT_LIMIT = 20_000
_HISTORY_PAIR_LIMIT = 100
_CLEANUP_GRACE_SECONDS = 0.25
_PIPE_JOIN_SECONDS = 0.5

_DESTRUCTIVE_COMMANDS = {
    "rm",
    "rmdir",
    "unlink",
    "shred",
    "wipe",
    "del",
    "rd",
    "erase",
    "mkfs",
    "dd",
}
_PRIVILEGE_COMMANDS = {
    "sudo",
    "su",
    "doas",
    "pkexec",
    "runas",
    "chown",
    "chmod",
    "useradd",
    "usermod",
    "userdel",
    "groupadd",
    "groupmod",
    "groupdel",
    "passwd",
    "adduser",
    "deluser",
    "addgroup",
    "delgroup",
    "net",
    "sc",
}


class _CommandRejected(ValueError):
    """Expected command-policy rejection with a safe, static reason."""


class _ProcessStartError(Exception):
    """Process creation failed before a child was available."""


def _executable_basename(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    if name.endswith(".exe"):
        name = name[:-4]
    return name


def _is_windows_absolute(value: str) -> bool:
    try:
        return PureWindowsPath(value).is_absolute()
    except (TypeError, ValueError):
        return False


def _validate_command_string(command: str) -> None:
    if not command.strip():
        raise _CommandRejected("command must not be empty")
    if "\x00" in command:
        raise _CommandRejected("NUL characters are unsupported")


def _extract_command_segments(command: str) -> list[str]:
    """Split a shell command on basic separators for best-effort screening."""
    return [
        part.strip()
        for part in re.split(r"(?:&&|\|\||[;\n\r|])", command)
        if part.strip()
    ]


def _screen_command(command: str) -> None:
    """Best-effort destructive and privilege screening; network & shell syntax allowed."""
    for segment in _extract_command_segments(command):
        tokens = re.split(r"\s+", segment)
        idx = 0
        while idx < len(tokens) and re.match(
            r"^[A-Za-z_][A-Za-z0-9_]*=.*$", tokens[idx]
        ):
            idx += 1
        segment_tokens = tokens[idx:]
        if not segment_tokens:
            continue

        names = [_executable_basename(t.strip("\"'")) for t in segment_tokens]
        if any(name in _DESTRUCTIVE_COMMANDS for name in names):
            raise _CommandRejected("recognizable destructive commands are not allowed")
        if "find" in names and any(
            t.casefold() == "-delete" for t in segment_tokens[1:]
        ):
            raise _CommandRejected("find deletion operations are not allowed")
        if any(name in _PRIVILEGE_COMMANDS for name in names):
            raise _CommandRejected(
                "privilege, permission, and identity changes are not allowed"
            )
        if "git" in names:
            git_index = names.index("git")
            later_names = names[git_index + 1 :]
            if "clean" in later_names:
                clean_index = git_index + 1 + later_names.index("clean")
                clean_options = [
                    t.casefold() for t in segment_tokens[clean_index + 1 :]
                ]
                if any(
                    option == "--force"
                    or (option.startswith("-") and "f" in option[1:])
                    for option in clean_options
                ):
                    raise _CommandRejected(
                        "destructive git clean operations are not allowed"
                    )
                if any(
                    option in {"-d", "-x", "-X", "--directories", "--ignored"}
                    for option in clean_options
                ):
                    raise _CommandRejected(
                        "destructive git clean options are not allowed"
                    )


def _resolve_cwd(
    workspace_root: Path,
    cwd: str | None,
) -> Path:
    workspace_root.mkdir(parents=True, exist_ok=True)
    root = workspace_root.resolve(strict=True)
    if not root.is_dir():
        raise OSError("workspace root is not a directory")

    if not cwd:
        return root

    if cwd.startswith("~"):
        raise _CommandRejected("home-relative paths are outside the workspace")
    if os.name != "nt" and _is_windows_absolute(cwd):
        raise _CommandRejected(
            "platform-specific absolute paths are outside the workspace"
        )

    candidate = Path(cwd)
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise _CommandRejected("cwd escapes the configured workspace")
    if not resolved.exists() or not resolved.is_dir():
        raise _CommandRejected("cwd does not exist or is not a directory")
    return resolved


def _venv_bin_dir(venv_path: Path) -> Path | None:
    posix_bin = venv_path / "bin"
    if (posix_bin / "python").exists() or (posix_bin / "python3").exists():
        return posix_bin
    win_bin = venv_path / "Scripts"
    if (win_bin / "python.exe").exists():
        return win_bin
    return None


def _find_venvs_in_dir(directory: Path) -> list[Path]:
    found: list[Path] = []
    for name in (".venv", "venv"):
        candidate = (directory / name).resolve(strict=False)
        if _venv_bin_dir(candidate) is not None and candidate not in found:
            found.append(candidate)
    return found


def _discover_venv(
    cwd: Path,
    workspace_root: Path,
    explicit_venv: Path | None,
) -> tuple[Path | None, str | None]:
    """Return (venv_root, venv_status_note).

    Walks from `cwd` up to `workspace_root` (inclusive) without scanning
    sibling/child projects. Never guesses across multiple virtual environments.
    """
    if explicit_venv is not None:
        resolved_explicit = (
            explicit_venv
            if explicit_venv.is_absolute()
            else (workspace_root / explicit_venv)
        ).resolve(strict=False)
        if _venv_bin_dir(resolved_explicit) is not None:
            return resolved_explicit, str(resolved_explicit)
        return None, f"explicit venv_path invalid ({resolved_explicit})"

    root_resolved = workspace_root.resolve(strict=False)
    ancestors: list[Path] = []
    current = cwd.resolve(strict=False)
    while True:
        ancestors.append(current)
        if current == root_resolved or current.parent == current:
            break
        if not current.is_relative_to(root_resolved):
            break
        current = current.parent

    for directory in ancestors:
        matches = _find_venvs_in_dir(directory)
        if len(matches) == 1:
            return matches[0], str(matches[0])
        if len(matches) > 1:
            names = ", ".join(str(m) for m in matches)
            return (
                None,
                f"ambiguous ({names}); pass cwd to a project folder or set venv_path",
            )

    return None, None


def _build_environment(
    cwd: Path,
    workspace_root: Path,
    explicit_venv: Path | None,
) -> tuple[dict[str, str], str | None]:
    base_path = os.environ.get("PATH") or os.defpath
    env: dict[str, str] = {
        "PATH": base_path,
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
        "GIT_PAGER": "cat",
    }
    if os.name == "nt":
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        if system_root:
            env["SystemRoot"] = system_root

    venv_dir, venv_note = _discover_venv(cwd, workspace_root, explicit_venv)
    if venv_dir is not None:
        bin_dir = _venv_bin_dir(venv_dir)
        if bin_dir is not None:
            env["VIRTUAL_ENV"] = str(venv_dir)
            env["PATH"] = f"{bin_dir}{os.pathsep}{base_path}"
            return env, venv_note

    return env, venv_note


def _record_attempt(state: dict[str, Any], command_marker: str, result: str) -> None:
    history = state.setdefault("command_history", [])
    history.extend((command_marker, result))
    excess_pairs = len(history) // 2 - _HISTORY_PAIR_LIMIT
    if excess_pairs > 0:
        del history[: excess_pairs * 2]


def _read_bounded(stream: Any, result: dict[str, Any], key: str) -> None:
    if stream is None:
        return
    buffer = bytearray()
    truncated = False
    try:
        while True:
            chunk = stream.read(4096)
            if not chunk:
                break
            remaining = _OUTPUT_LIMIT - len(buffer)
            if remaining > 0:
                buffer.extend(chunk[:remaining])
            if len(chunk) > remaining:
                truncated = True
    except Exception:
        truncated = True
    result[key] = bytes(buffer).decode("utf-8", errors="replace")
    result[f"{key}_truncated"] = truncated


def _terminate_process(process: Any) -> bool:
    try:
        if os.name == "posix" and getattr(process, "pid", None) is not None:
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
    except Exception:
        try:
            process.terminate()
        except Exception:
            pass
    try:
        process.wait(timeout=_CLEANUP_GRACE_SECONDS)
        return True
    except Exception:
        pass
    try:
        if os.name == "posix" and getattr(process, "pid", None) is not None:
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except Exception:
        try:
            process.kill()
        except Exception:
            pass
    try:
        process.wait(timeout=_CLEANUP_GRACE_SECONDS)
        return True
    except Exception:
        return False


def _render_result(
    outcome: str,
    *,
    returncode: int | None = None,
    stdout: str = "",
    stderr: str = "",
    stdout_truncated: bool = False,
    stderr_truncated: bool = False,
    detail: str | None = None,
    venv_note: str | None = None,
) -> str:
    stdout_part = stdout[:_OUTPUT_LIMIT]
    remaining = _OUTPUT_LIMIT - len(stdout_part)
    stderr_part = stderr[:remaining]
    truncated = (
        stdout_truncated
        or stderr_truncated
        or len(stdout) > len(stdout_part)
        or len(stderr) > len(stderr_part)
    )
    status = outcome
    if returncode is not None:
        status += f" (exit status {returncode})"
    if detail:
        status += f" ({detail})"
    venv_line = f"venv: {venv_note}\n" if venv_note else ""
    stdout_text = stdout_part if stdout_part else "(empty)"
    stderr_text = stderr_part if stderr_part else "(empty)"
    result = (
        f"Command {status}.\n"
        f"{venv_line}"
        f"stdout:\n{stdout_text}\n"
        f"stderr:\n{stderr_text}"
    )
    if truncated:
        result += "\n[Output truncated; captured-output limit is 20000 characters.]"
    return result


def _build_shell_argv(command: str) -> list[str]:
    if os.name == "nt":
        return ["cmd.exe", "/d", "/s", "/c", command]
    shell_path = "/bin/bash" if Path("/bin/bash").exists() else "/bin/sh"
    return [shell_path, "-c", command]


def _execute(
    command: str,
    cwd: Path,
    env: dict[str, str],
    venv_note: str | None,
    timeout: float | None,
    popen_factory: Callable[..., Any] | None,
) -> str:
    kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "shell": False,
        "env": env,
        "close_fds": True,
    }
    if os.name == "posix":
        kwargs["start_new_session"] = True
    elif os.name == "nt" and hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    argv = _build_shell_argv(command)
    factory = popen_factory if popen_factory is not None else subprocess.Popen
    try:
        process = factory(argv, **kwargs)
    except Exception as exc:
        raise _ProcessStartError(type(exc).__name__) from None

    captured: dict[str, Any] = {}
    readers = [
        threading.Thread(
            target=_read_bounded, args=(process.stdout, captured, "stdout"), daemon=True
        ),
        threading.Thread(
            target=_read_bounded, args=(process.stderr, captured, "stderr"), daemon=True
        ),
    ]
    for reader in readers:
        reader.start()

    timed_out = False
    cleanup_confirmed = True
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        cleanup_confirmed = _terminate_process(process)
    except Exception:
        cleanup_confirmed = _terminate_process(process)
        raise

    for reader in readers:
        reader.join(_PIPE_JOIN_SECONDS)
    readers_still_running = any(reader.is_alive() for reader in readers)
    if readers_still_running:
        captured["stdout_truncated"] = True
        captured["stderr_truncated"] = True
    else:
        for stream in (process.stdout, process.stderr):
            try:
                if stream is not None:
                    stream.close()
            except Exception:
                pass

    if timed_out:
        detail = (
            "process cleanup could not be confirmed" if not cleanup_confirmed else None
        )
        return _render_result(
            "timed out",
            stdout=captured.get("stdout", ""),
            stderr=captured.get("stderr", ""),
            stdout_truncated=captured.get("stdout_truncated", False),
            stderr_truncated=captured.get("stderr_truncated", False),
            detail=detail,
            venv_note=venv_note,
        )
    return _render_result(
        "completed",
        returncode=process.returncode,
        stdout=captured.get("stdout", ""),
        stderr=captured.get("stderr", ""),
        stdout_truncated=captured.get("stdout_truncated", False),
        stderr_truncated=captured.get("stderr_truncated", False),
        venv_note=venv_note,
    )


class CommandLineModule(Module):
    """Host command execution with shell syntax, ancestor-scoped venv PATH, and optional cwd."""

    tool_schema = [
        {
            "type": "function",
            "name": "run_command",
            "description": (
                "Run a non-interactive shell command on the host with pipes, chaining, "
                "redirection, and outbound network access allowed. Auto-detects a Python "
                "virtual environment from cwd up to workspace_root (never scanning sibling "
                "projects) and prepends its bin directory to PATH. Destructive and privilege "
                "commands are rejected."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Shell command to execute (e.g. 'pytest tests/' or 'ruff check . && pytest').",
                    },
                    "cwd": {
                        "type": "string",
                        "description": (
                            "Optional working directory relative to workspace_root (or inside it). "
                            "Defaults to workspace_root."
                        ),
                    },
                },
                "required": ["command"],
                "additionalProperties": False,
            },
        }
    ]
    system_prompt = [
        """Use run_command for non-interactive shell commands (tests, linters, git, package installs).
        Shell syntax (&&, ||, |, redirects, globs) and network access are allowed; destructive and privilege commands are blocked.
        Pass 'cwd' to target a specific project directory inside the workspace (e.g. 'launch').
        Virtual environments are auto-detected from cwd up to workspace_root (no need to run 'source activate').
        If output reports an ambiguous venv, pass 'cwd' to the specific project folder or ask to configure venv_path.
        Interactive prompts fail fast via DEVNULL; pass non-interactive flags where needed.""",
    ]

    def __init__(
        self,
        workspace_root: str | os.PathLike[str] | None = None,
        *,
        venv_path: str | os.PathLike[str] | None = None,
        timeout: float | None = None,
        popen_factory: Callable[..., Any] | None = None,
    ) -> None:
        if timeout is not None:
            if isinstance(timeout, bool) or not isinstance(timeout, Real):
                raise ValueError(
                    "timeout must be a finite positive real number or None"
                )
            timeout_value: float | None = float(timeout)
            if not math.isfinite(timeout_value) or timeout_value <= 0:
                raise ValueError(
                    "timeout must be a finite positive real number or None"
                )
        else:
            timeout_value = None

        self.state = {"command_history": []}
        configured_root = (
            Path(workspace_root)
            if workspace_root is not None
            else Path.cwd() / "workspace"
        )
        self._workspace_root = (
            configured_root
            if configured_root.is_absolute()
            else Path.cwd() / configured_root
        )
        self._venv_path = Path(venv_path) if venv_path is not None else None
        self._timeout = timeout_value
        self._popen_factory = popen_factory

    def apply_to(self, agent) -> None:
        reserved = (
            "_command_line_workspace_root",
            "_command_line_venv_path",
            "_command_line_timeout",
            "_command_line_popen_factory",
        )
        if any(hasattr(agent, name) for name in reserved):
            raise ValueError(
                "Module attachment collision: reserved command configuration attribute"
            )
        super().apply_to(agent)
        agent._command_line_workspace_root = self._workspace_root
        agent._command_line_venv_path = self._venv_path
        agent._command_line_timeout = self._timeout
        agent._command_line_popen_factory = self._popen_factory

    def run_command(self, tool_args: dict[str, Any] | None = None) -> str:
        command_marker: str
        if not isinstance(tool_args, dict):
            command_marker = (
                f"<invalid command: arguments type={type(tool_args).__name__}>"
            )
            result = "Invalid input: tool arguments must be an object."
        elif "command" not in tool_args:
            command_marker = "<invalid command: missing>"
            result = "Invalid input: required command field is missing."
        else:
            command = tool_args["command"]
            cwd_arg = tool_args.get("cwd")
            if not isinstance(command, str):
                command_marker = (
                    f"<invalid command: non-string type={type(command).__name__}>"
                )
                result = "Invalid input: command must be a string."
            elif cwd_arg is not None and not isinstance(cwd_arg, str):
                command_marker = command
                result = "Invalid input: cwd must be a string when provided."
            else:
                command_marker = (
                    command if not cwd_arg else f"[cwd={cwd_arg}] {command}"
                )
                try:
                    _validate_command_string(command)
                    _screen_command(command)
                    workspace = self._command_line_workspace_root
                    resolved_cwd = _resolve_cwd(workspace, cwd_arg)
                    env, venv_note = _build_environment(
                        resolved_cwd,
                        workspace,
                        self._command_line_venv_path,
                    )
                    result = _execute(
                        command,
                        resolved_cwd,
                        env,
                        venv_note,
                        self._command_line_timeout,
                        self._command_line_popen_factory,
                    )
                except _CommandRejected as exc:
                    result = f"Command rejected: {exc}."
                except _ProcessStartError as exc:
                    result = f"Process start failed ({exc})."
                except subprocess.TimeoutExpired:
                    result = "Command timed out; process termination was attempted."
                except Exception as exc:
                    result = f"Command execution error ({type(exc).__name__}); no traceback is available."

        _record_attempt(self.state, command_marker, result)
        logger.info(
            "Command invocation recorded | operation=run_command, outcome=%s, result_char_count=%d, history_pair_count=%d",
            "invalid_input"
            if command_marker.startswith("<invalid command:")
            else "completed",
            len(result),
            len(self.state.get("command_history", [])) // 2,
        )
        return result
