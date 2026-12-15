from __future__ import annotations

import logging
import math
import os
import re
import shlex
import signal
import subprocess
import threading
import time
from numbers import Real
from pathlib import Path, PureWindowsPath
from typing import Any, Callable

from .module import Module


logger = logging.getLogger(__name__)
_OUTPUT_LIMIT = 20_000
_HISTORY_PAIR_LIMIT = 100
_CLEANUP_GRACE_SECONDS = 0.25
_PIPE_JOIN_SECONDS = 0.5
_PATH_OPTIONS = {
    "--path", "--file", "--config", "--output", "--directory", "--root",
    "--target", "--input", "--dir", "--cwd", "--include", "--library",
    "-o", "-i", "-c", "-d", "-I", "-L",
}
_PATH_KEY_RE = re.compile(r"(?:path|file|dir|root|output|input|config|target|directory)$", re.I)

_SHELL_WRAPPERS = {
    "sh", "bash", "zsh", "dash", "fish", "ksh", "csh", "tcsh",
    "powershell", "pwsh", "cmd", "command.com", "env", "nohup", "setsid",
    "start", "xargs",
}
_FIXED_DIRECTORY_COMMANDS = {"cd", "pushd", "popd"}
_DESTRUCTIVE_COMMANDS = {
    "rm", "rmdir", "unlink", "shred", "wipe", "del", "rd", "erase",
    "mkfs", "dd",
}
_PRIVILEGE_COMMANDS = {
    "sudo", "su", "doas", "pkexec", "runas", "chown", "chmod",
    "useradd", "usermod", "userdel", "groupadd", "groupmod", "groupdel",
    "passwd", "adduser", "deluser", "addgroup", "delgroup", "net", "sc",
}
_NETWORK_COMMANDS = {
    "curl", "wget", "nc", "ncat", "netcat", "socat", "telnet", "ftp",
    "ssh", "scp", "sftp", "tftp", "irm", "iwr", "bitsadmin", "httpd",
    "apache2", "nginx", "smtpd",
}
_DAEMON_FLAGS = {"--daemon", "--background", "--detach", "-daemon", "-background"}


class _CommandRejected(ValueError):
    """Expected command-policy rejection with a safe, static reason."""


class _ProcessStartError(Exception):
    """Process creation failed before a child was available."""


def _tokenize_windows(command: str) -> list[str]:
    """Split ordinary Windows argv quoting without invoking a command interpreter."""
    tokens: list[str] = []
    index = 0
    length = len(command)
    while index < length:
        while index < length and command[index].isspace():
            index += 1
        if index >= length:
            break
        token: list[str] = []
        quoted = False
        started = False
        while index < length:
            if command[index].isspace() and not quoted:
                break
            slash_count = 0
            while index < length and command[index] == "\\\\":
                slash_count += 1
                index += 1
            if index < length and command[index] == '"':
                token.extend("\\\\" * (slash_count // 2))
                if slash_count % 2:
                    token.append('"')
                else:
                    quoted = not quoted
                started = True
                index += 1
                continue
            token.extend("\\\\" * slash_count)
            if index >= length or (command[index].isspace() and not quoted):
                break
            token.append(command[index])
            started = True
            index += 1
        if quoted:
            raise _CommandRejected("malformed command quoting")
        if started or token:
            tokens.append("".join(token))
        while index < length and command[index].isspace():
            index += 1
    return tokens


def _executable_basename(value: str) -> str:
    name = value.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    if name.endswith(".exe"):
        name = name[:-4]
    return name


def _parse_command(command: str) -> list[str]:
    if not command.strip():
        raise _CommandRejected("command must not be empty")
    if "\x00" in command:
        raise _CommandRejected("NUL characters are unsupported")
    if any(char in command for char in ";&|<>`$%\r\n"):
        raise _CommandRejected("shell control or expansion syntax is unsupported")
    if os.name != "nt" and re.search(r"(?i)(?:[A-Z]:[\\/]|\\\\)", command):
        raise _CommandRejected("platform-specific absolute paths are unsupported on this host")
    try:
        tokens = _tokenize_windows(command) if os.name == "nt" else shlex.split(command, posix=True, comments=False)
    except ValueError:
        raise _CommandRejected("malformed command quoting") from None
    if not tokens or not tokens[0]:
        raise _CommandRejected("command must include an executable")
    return tokens


def _screen_invocation(tokens: list[str]) -> None:
    executable = _executable_basename(tokens[0])
    if executable in _SHELL_WRAPPERS:
        raise _CommandRejected("shell and command-wrapper invocations are not allowed")
    if executable in _FIXED_DIRECTORY_COMMANDS:
        raise _CommandRejected("working-directory changes are not supported")

    names = [_executable_basename(token) for token in tokens]
    if any(name in _SHELL_WRAPPERS for name in names[1:]):
        raise _CommandRejected("nested shell and command-wrapper invocations are not allowed")
    if any(name in _FIXED_DIRECTORY_COMMANDS for name in names[1:]):
        raise _CommandRejected("working-directory changes are not supported")

    if any(name in _DESTRUCTIVE_COMMANDS for name in names):
        raise _CommandRejected("recognizable destructive commands are not allowed")
    if "find" in names and any(token.casefold() == "-delete" for token in tokens[1:]):
        raise _CommandRejected("find deletion operations are not allowed")
    if "xargs" in names and "rm" in names:
        raise _CommandRejected("xargs deletion operations are not allowed")
    if "git" in names:
        git_index = names.index("git")
        later_names = names[git_index + 1:]
        if "clean" in later_names:
            clean_index = git_index + 1 + later_names.index("clean")
            clean_options = [token.casefold() for token in tokens[clean_index + 1:]]
            if any(option == "--force" or option.startswith("-") and "f" in option[1:] for option in clean_options):
                raise _CommandRejected("destructive git clean operations are not allowed")
            if any(option in {"-d", "-x", "-X", "--directories", "--ignored"} for option in clean_options):
                raise _CommandRejected("destructive git clean options are not allowed")

    if any(name in _PRIVILEGE_COMMANDS for name in names):
        raise _CommandRejected("privilege, permission, and identity changes are not allowed")
    if any(name in _NETWORK_COMMANDS for name in names):
        raise _CommandRejected("direct network and download utilities are not allowed")
    if "http.server" in {token.casefold() for token in tokens}:
        raise _CommandRejected("direct network listener modules are not allowed")
    if executable == "php" and any(token.casefold() == "-s" for token in tokens[1:]):
        raise _CommandRejected("direct network listener forms are not allowed")
    if any(token.casefold() in _DAEMON_FLAGS for token in tokens[1:]):
        raise _CommandRejected("daemon and background launch forms are not allowed")
    if any(name in {"daemonize", "start-stop-daemon", "systemd-run", "at", "batch"} for name in names):
        raise _CommandRejected("daemon and background launch forms are not allowed")
    if any(token.casefold() in {"-encodedcommand", "-enc", "-e"} for token in tokens[1:]) and executable in {"powershell", "pwsh"}:
        raise _CommandRejected("encoded command execution is not allowed")


def _is_windows_absolute(value: str) -> bool:
    try:
        return PureWindowsPath(value).is_absolute()
    except (TypeError, ValueError):
        return False


def _path_option_value(token: str) -> str | None:
    folded = token.casefold()
    if folded in _PATH_OPTIONS:
        return ""
    if "=" in token:
        key, value = token.split("=", 1)
        option_key = key.lstrip("-")
        if key.startswith("-") and (key in _PATH_OPTIONS or _PATH_KEY_RE.search(option_key)):
            return value
        if _PATH_KEY_RE.search(key):
            return value
    for short in ("-o", "-i", "-c", "-d", "-I", "-L"):
        if token.startswith(short) and len(token) > len(short):
            return token[len(short):]
    return None


def _looks_like_path(value: str) -> bool:
    return (
        value.startswith(("/", "\\", "~", "./", "../", ".\\", "..\\"))
        or "/" in value
        or "\\" in value
        or value in {".", ".."}
        or _is_windows_absolute(value)
    )


def _validate_one_path(value: str, root: Path) -> None:
    if not value:
        return
    if _is_windows_absolute(value):
        if os.name != "nt":
            raise _CommandRejected("platform-specific absolute paths are outside this workspace")
        try:
            target = Path(value).resolve(strict=False)
            if not target.is_relative_to(root):
                raise _CommandRejected("path escapes the configured workspace")
        except _CommandRejected:
            raise
        except (OSError, RuntimeError, ValueError):
            raise _CommandRejected("path could not be safely resolved") from None
        return
    if value.startswith("~"):
        raise _CommandRejected("home-relative paths are outside the configured workspace")
    try:
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = root / candidate
        target = candidate.resolve(strict=False)
        if not target.is_relative_to(root):
            raise _CommandRejected("path escapes the configured workspace")
    except _CommandRejected:
        raise
    except (OSError, RuntimeError, ValueError):
        raise _CommandRejected("path could not be safely resolved") from None


def _validate_paths(tokens: list[str], root: Path) -> None:
    for index, token in enumerate(tokens):
        option_value = _path_option_value(token)
        if option_value is not None:
            if option_value:
                _validate_one_path(option_value, root)
            elif index + 1 < len(tokens):
                _validate_one_path(tokens[index + 1], root)

        if "=" in token:
            key, value = token.split("=", 1)
            if _PATH_KEY_RE.search(key):
                _validate_one_path(value, root)
        elif _looks_like_path(token):
            # A bare executable discovered through controlled PATH is a program name,
            # while explicit executable paths are checked like all other path tokens.
            if index != 0 or _looks_like_path(token):
                _validate_one_path(token, root)


def _build_environment() -> dict[str, str]:
    environment = {"PATH": os.defpath, "LANG": "C", "LC_ALL": "C"}
    if os.name == "nt":
        # Windows process creation may require SystemRoot; no other host variables pass through.
        system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
        if system_root:
            environment["SystemRoot"] = system_root
    return environment


def _record_attempt(state: dict[str, Any], command_marker: str, result: str) -> None:
    history = state.setdefault("command_history", [])
    history.extend((command_marker, result))
    excess_pairs = len(history) // 2 - _HISTORY_PAIR_LIMIT
    if excess_pairs > 0:
        del history[:excess_pairs * 2]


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
) -> str:
    stdout_part = stdout[:_OUTPUT_LIMIT]
    remaining = _OUTPUT_LIMIT - len(stdout_part)
    stderr_part = stderr[:remaining]
    truncated = stdout_truncated or stderr_truncated or len(stdout) > len(stdout_part) or len(stderr) > len(stderr_part)
    status = outcome
    if returncode is not None:
        status += f" (exit status {returncode})"
    if detail:
        status += f" ({detail})"
    stdout_text = stdout_part if stdout_part else "(empty)"
    stderr_text = stderr_part if stderr_part else "(empty)"
    result = f"Command {status}.\nstdout:\n{stdout_text}\nstderr:\n{stderr_text}"
    if truncated:
        result += "\n[Output truncated; captured-output limit is 20000 characters.]"
    return result


def _execute(tokens: list[str], workspace: Path, timeout: float, popen_factory: Callable[..., Any] | None) -> str:
    workspace.mkdir(parents=True, exist_ok=True)
    root = workspace.resolve(strict=True)
    if not root.is_dir():
        raise OSError("workspace root is not a directory")
    _validate_paths(tokens, root)

    kwargs: dict[str, Any] = {
        "cwd": str(root),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "shell": False,
        "env": _build_environment(),
        "close_fds": True,
    }
    if os.name == "posix":
        kwargs["start_new_session"] = True
    elif os.name == "nt" and hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    factory = popen_factory if popen_factory is not None else subprocess.Popen
    try:
        process = factory(tokens, **kwargs)
    except Exception as exc:
        raise _ProcessStartError(type(exc).__name__) from None
    captured: dict[str, Any] = {}
    readers = [
        threading.Thread(target=_read_bounded, args=(process.stdout, captured, "stdout"), daemon=True),
        threading.Thread(target=_read_bounded, args=(process.stderr, captured, "stderr"), daemon=True),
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
        # Avoid a potentially blocking close when a detached descendant retains a pipe.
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
        detail = "process cleanup could not be confirmed" if not cleanup_confirmed else None
        return _render_result(
            "timed out", stdout=captured.get("stdout", ""), stderr=captured.get("stderr", ""),
            stdout_truncated=captured.get("stdout_truncated", False),
            stderr_truncated=captured.get("stderr_truncated", False), detail=detail,
        )
    return _render_result(
        "completed", returncode=process.returncode,
        stdout=captured.get("stdout", ""), stderr=captured.get("stderr", ""),
        stdout_truncated=captured.get("stdout_truncated", False),
        stderr_truncated=captured.get("stderr_truncated", False),
    )


class CommandLineModule(Module):
    """Opt-in, screened single-command execution; not an operating-system sandbox."""

    tool_schema = [
        {
            "type": "function",
            "name": "run_command",
            "description": (
                "Run one executable and its ordinary arguments without a shell, in the fixed workspace directory. "
                "Shell syntax, risky commands, and detectable paths outside the workspace are rejected. Runtime and "
                "captured output are bounded. Screening is not a sandbox: allowed programs may access host resources."
            ),
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "One executable followed by ordinary arguments; no shell syntax."}},
                "required": ["command"],
                "additionalProperties": False,
            },
        }
    ]
    system_prompt = [
        "Use run_command only for a single non-interactive command; shell syntax, destructive, privilege, and direct network commands are rejected. The process runs from the configured workspace with bounded time and output. This screening is not a sandbox, so allowed programs may access resources available to the host account.",
    ]

    def __init__(
        self,
        workspace_root: str | os.PathLike[str] | None = None,
        *,
        timeout: float = 30.0,
        popen_factory: Callable[..., Any] | None = None,
    ) -> None:
        if isinstance(timeout, bool) or not isinstance(timeout, Real):
            raise ValueError("timeout must be a finite real number greater than zero and at most 60 seconds")
        timeout_value = float(timeout)
        if not math.isfinite(timeout_value) or timeout_value <= 0 or timeout_value > 60:
            raise ValueError("timeout must be a finite real number greater than zero and at most 60 seconds")
        self.state = {"command_history": []}
        configured_root = Path(workspace_root) if workspace_root is not None else Path.cwd() / "workspace"
        self._workspace_root = configured_root if configured_root.is_absolute() else Path.cwd() / configured_root
        self._timeout = timeout_value
        self._popen_factory = popen_factory

    def apply_to(self, agent) -> None:
        reserved = (
            "_command_line_workspace_root",
            "_command_line_timeout",
            "_command_line_popen_factory",
        )
        if any(hasattr(agent, name) for name in reserved):
            raise ValueError("Module attachment collision: reserved command configuration attribute")
        super().apply_to(agent)
        agent._command_line_workspace_root = self._workspace_root
        agent._command_line_timeout = self._timeout
        agent._command_line_popen_factory = self._popen_factory

    def run_command(self, tool_args: dict[str, Any] | None = None) -> str:
        command_marker: str
        command: Any = None
        if not isinstance(tool_args, dict):
            command_marker = f"<invalid command: arguments type={type(tool_args).__name__}>"
            result = "Invalid input: tool arguments must be an object."
        elif "command" not in tool_args:
            command_marker = "<invalid command: missing>"
            result = "Invalid input: required command field is missing."
        else:
            command = tool_args["command"]
            if not isinstance(command, str):
                command_marker = f"<invalid command: non-string type={type(command).__name__}>"
                result = "Invalid input: command must be a string."
            else:
                command_marker = command
                try:
                    tokens = _parse_command(command)
                    _screen_invocation(tokens)
                    workspace = self._command_line_workspace_root
                    timeout = self._command_line_timeout
                    result = _execute(tokens, workspace, timeout, self._command_line_popen_factory)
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
            "invalid_input" if command_marker.startswith("<invalid command:") else "completed",
            len(result), len(self.state.get("command_history", [])) // 2,
        )
        return result
