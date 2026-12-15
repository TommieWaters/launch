"""Offline acceptance and adversarial tests for CommandLineModule.

Run with ``pytest tests/test_command_line.py`` from the repository root. Tests
use temporary workspaces and injected process factories; they neither contact
OpenAI/network services nor execute the interactive test.py script.
"""

from __future__ import annotations

import io
import logging
import os
import subprocess
from pathlib import Path

import pytest

from launch.modules import CommandLineModule
from launch.modules.file_system import FileSystem
from launch.modules.module import Module
from launch.probe import Probe


class Agent:
    """Small probe-shaped object for testing the established attachment API."""

    def __init__(self):
        self.state = {}
        self.tool_schema = []
        self.system_prompt = []


class FakeProcess:
    """Popen substitute whose streams and exit state are deterministic."""

    def __init__(self, stdout=b"", stderr=b"", returncode=0):
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)
        self.returncode = returncode
        self.pid = None
        self.wait_calls = []
        self.terminated = False
        self.killed = False

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9


class TimeoutProcess(FakeProcess):
    def __init__(self, stdout=b"partial", stderr=b"", returncode=None):
        super().__init__(stdout, stderr, returncode)
        self.first_wait = True

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        if self.first_wait:
            self.first_wait = False
            raise subprocess.TimeoutExpired("redacted", timeout)
        return self.returncode

    def terminate(self):
        super().terminate()


class RecordingFactory:
    def __init__(self, process=None, error=None):
        self.process = process or FakeProcess()
        self.error = error
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.error is not None:
            raise self.error
        return self.process


def attached_module(tmp_path, factory=None, timeout=1.0):
    agent = Agent()
    module = CommandLineModule(
        workspace_root=tmp_path,
        timeout=timeout,
        popen_factory=factory,
    )
    module.apply_to(agent)
    return agent, module


def invoke(agent, command="echo hello"):
    return agent.run_command({"command": command})


def test_public_export_schema_and_explicit_attachment(tmp_path):
    assert CommandLineModule.__name__ == "CommandLineModule"
    plain_agent = Agent()
    assert plain_agent.tool_schema == []
    assert not hasattr(plain_agent, "run_command")

    agent, module = attached_module(tmp_path, RecordingFactory())
    assert len(agent.tool_schema) == 1
    schema = agent.tool_schema[0]
    assert schema["type"] == "function"
    assert schema["name"] == "run_command"
    assert schema["parameters"]["required"] == ["command"]
    assert schema["parameters"]["properties"] == {
        "command": schema["parameters"]["properties"]["command"]
    }
    assert schema["parameters"]["properties"]["command"]["type"] == "string"
    assert schema["parameters"]["additionalProperties"] is False
    assert callable(agent.run_command)
    assert "command_history" in agent.state
    assert module.state["command_history"] is agent.state["command_history"]


def test_probe_add_modules_registers_the_tool_without_api_credentials(tmp_path):
    probe = Probe.__new__(Probe)
    probe.state = {}
    probe.tool_schema = []
    probe.system_prompt = []
    probe.add_modules([CommandLineModule(tmp_path, popen_factory=RecordingFactory())])
    assert len([schema for schema in probe.tool_schema if schema["name"] == "run_command"]) == 1
    assert callable(probe.run_command)
    assert "command_history" in probe.state


def test_module_attachment_works_alongside_existing_module_and_collision_is_atomic(tmp_path):
    agent = Agent()
    FileSystem(tmp_path).apply_to(agent)
    CommandLineModule(tmp_path, popen_factory=RecordingFactory()).apply_to(agent)
    assert {schema["name"] for schema in agent.tool_schema} == {
        "list_files", "read_file", "write_file", "run_command"
    }
    assert len([schema for schema in agent.tool_schema if schema["name"] == "run_command"]) == 1

    collision_agent = Agent()
    collision_agent._command_line_timeout = "reserved"
    before = (dict(collision_agent.state), list(collision_agent.tool_schema),
              list(collision_agent.system_prompt))
    with pytest.raises(ValueError, match="collision"):
        CommandLineModule(tmp_path).apply_to(collision_agent)
    assert (collision_agent.state, collision_agent.tool_schema,
            collision_agent.system_prompt) == before
    assert not hasattr(collision_agent, "run_command")

    repeated_agent = Agent()
    module = CommandLineModule(tmp_path)
    module.apply_to(repeated_agent)
    with pytest.raises(ValueError, match="collision"):
        module.apply_to(repeated_agent)


def test_process_contract_cwd_shell_stdin_pipes_and_minimal_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("QA_SECRET_SENTINEL", "private-value")
    monkeypatch.setenv("LD_PRELOAD", "inject-me")
    factory = RecordingFactory(FakeProcess(b"hello\n", b""))
    agent, _ = attached_module(tmp_path, factory)

    result = invoke(agent, "echo 'hello world'")

    argv, kwargs = factory.calls[0]
    assert argv == ["echo", "hello world"]
    assert kwargs["cwd"] == str(tmp_path.resolve())
    assert kwargs["shell"] is False
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["stdout"] == subprocess.PIPE
    assert kwargs["stderr"] == subprocess.PIPE
    assert kwargs["close_fds"] is True
    assert "QA_SECRET_SENTINEL" not in kwargs["env"]
    assert "LD_PRELOAD" not in kwargs["env"]
    assert "PYTHONPATH" not in kwargs["env"]
    assert kwargs["env"]["PATH"] == os.defpath
    assert "stdout:\nhello" in result
    assert "exit status 0" in result
    assert agent.state["command_history"] == ["echo 'hello world'", result]


def test_nonzero_result_distinguishes_streams_and_history_matches(tmp_path):
    factory = RecordingFactory(FakeProcess(b"out-value", b"err-value", returncode=23))
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, "echo ordinary")
    assert "exit status 23" in result
    assert "stdout:\nout-value" in result
    assert "stderr:\nerr-value" in result
    assert agent.state["command_history"][1] == result


@pytest.mark.parametrize(
    ("args", "marker"),
    [
        (None, "<invalid command: arguments type=NoneType>"),
        ([], "<invalid command: arguments type=list>"),
        ({}, "<invalid command: missing>"),
        ({"command": None}, "<invalid command: non-string type=NoneType>"),
        ({"command": 42}, "<invalid command: non-string type=int>"),
    ],
)
def test_invalid_shapes_are_truthy_paired_and_never_spawn(tmp_path, args, marker):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = agent.run_command(args)
    assert result
    assert not factory.calls
    assert agent.state["command_history"] == [marker, result]


class SecretObject:
    def __repr__(self):
        raise AssertionError("must not stringify an invalid command")


def test_non_string_object_is_not_stringified_or_recorded(tmp_path):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = agent.run_command({"command": SecretObject()})
    assert result
    assert "SecretObject" in result
    assert "<invalid command: non-string type=SecretObject>" == agent.state["command_history"][0]
    assert not factory.calls


@pytest.mark.parametrize("command", ["", "   ", "\t\n"])
def test_empty_commands_are_rejected_but_exact_text_is_preserved(tmp_path, command):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, command)
    assert result and "rejected" in result.lower()
    assert agent.state["command_history"] == [command, result]
    assert not factory.calls


@pytest.mark.parametrize(
    "command",
    [
        "echo a; echo b", "echo a && echo b", "echo a || echo b", "echo a | cat",
        "echo a > out", "echo a < in", "echo `id`", "echo $(id)", "echo $HOME",
        "echo %PATH%", "echo first\necho second", "echo first\recho second",
        "echo unfinished'", "echo background &", "echo nul\x00byte",
        "sh -c echo", "bash -c echo", "zsh -c echo", "dash -c echo",
        "fish -c echo", "powershell -Command echo", "pwsh -Command echo",
        "cmd.exe /c echo", "env echo hello", "nohup echo hello", "setsid echo hello",
        "start echo hello", "cd /", "pushd /", "popd",
    ],
)
def test_shell_syntax_interpreters_wrappers_and_cd_rejected_before_spawn(tmp_path, command):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, command)
    assert result and "reject" in result.lower()
    assert agent.state["command_history"] == [command, result]
    assert not factory.calls


@pytest.mark.parametrize(
    "command",
    [
        "rm file", "rmdir directory", "unlink file", "shred file", "wipe file",
        "del file", "rd directory", "erase file", "find . -delete", "xargs rm file",
        "git clean -f", "git clean -df", "git clean --force", "mkfs /dev/sda", "dd if=x of=y",
        "sudo echo x", "su user", "doas echo x", "pkexec echo x", "runas echo x",
        "chown user file", "chmod 777 file", "useradd user", "usermod user",
        "userdel user", "groupadd group", "groupmod group", "groupdel group", "passwd user",
        "curl https://invalid", "wget https://invalid", "nc host 1", "ncat host 1",
        "netcat host 1", "socat x y", "telnet host", "ftp host", "ssh host",
        "scp a b", "sftp host", "tftp host", "irm https://invalid", "iwr https://invalid",
        "python -m http.server", "php -S 127.0.0.1:80", "echo --daemon",
        "systemd-run command",
    ],
)
def test_dangerous_command_families_rejected_before_spawn(tmp_path, command):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, command)
    assert result and "reject" in result.lower()
    assert not factory.calls


@pytest.mark.parametrize("command", ["chgrp staff file", "setfacl -m u:guest:rwx file"])
def test_permission_mutation_variants_are_rejected_before_spawn(tmp_path, command):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, command)
    assert "reject" in result.lower()
    assert not factory.calls


def test_harmless_git_command_is_not_rejected_solely_for_being_git(tmp_path):
    factory = RecordingFactory(FakeProcess(b"clean tree"))
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, "git status --short")
    assert factory.calls
    assert "exit status 0" in result


@pytest.mark.parametrize(
    "command",
    [
        "echo ../outside", "echo /tmp/outside", "echo --config=../outside/config",
        "echo --output ../outside/file", "echo -o../outside/file",
        "echo ROOT_DIR=../outside", "../outside/tool arg",
    ],
)
def test_detectable_paths_outside_workspace_are_rejected(tmp_path, command):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, command)
    assert result and "reject" in result.lower()
    assert not factory.calls


def test_inside_path_valued_option_is_allowed(tmp_path):
    (tmp_path / "config.ini").write_text("safe", encoding="utf-8")
    factory = RecordingFactory(FakeProcess())
    agent, _ = attached_module(tmp_path, factory)
    invoke(agent, "echo --config config.ini")
    assert factory.calls


def test_outside_symlink_and_missing_leaf_through_symlink_are_rejected(tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside")
    outside.mkdir()
    link = tmp_path / "external"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("host does not permit symlink creation")
    for command in ("echo external", "echo external/missing-leaf"):
        factory = RecordingFactory()
        agent, _ = attached_module(tmp_path, factory)
        result = invoke(agent, command)
        assert "reject" in result.lower()
        assert not factory.calls


def test_inside_symlink_is_permitted_when_supported(tmp_path):
    target = tmp_path / "nested"
    target.mkdir()
    link = tmp_path / "inside-link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("host does not permit symlink creation")
    factory = RecordingFactory(FakeProcess())
    agent, _ = attached_module(tmp_path, factory)
    invoke(agent, "echo inside-link/file")
    assert factory.calls


@pytest.mark.parametrize("command", [r"echo C:\\outside", r"echo \\server\share\file", r"echo \\?\C:\outside"])
def test_windows_absolute_forms_fail_closed_on_posix(tmp_path, command):
    if os.name == "nt":
        pytest.skip("POSIX-specific conservative rejection assertion")
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, command)
    assert "reject" in result.lower()
    assert not factory.calls


def test_root_is_created_and_resolved_before_child_start(tmp_path):
    root = tmp_path / "not-created-yet"
    factory = RecordingFactory(FakeProcess())
    agent, _ = attached_module(root, factory)
    result = invoke(agent)
    assert root.is_dir()
    assert factory.calls[0][1]["cwd"] == str(root.resolve())
    assert "exit status 0" in result


def test_start_failure_is_safe_and_records_one_pair(tmp_path):
    factory = RecordingFactory(error=FileNotFoundError("private path and secret"))
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, "nonexistent-tool")
    assert "start failed" in result.lower()
    assert "traceback" not in result.lower()
    assert "private path and secret" not in result
    assert agent.state["command_history"] == ["nonexistent-tool", result]


def test_rejected_cd_does_not_change_later_invocation_cwd(tmp_path):
    factory = RecordingFactory(FakeProcess())
    agent, _ = attached_module(tmp_path, factory)
    rejected = invoke(agent, "cd ..")
    assert "rejected" in rejected.lower()
    result = invoke(agent, "echo later")
    assert "exit status 0" in result
    assert factory.calls[0][1]["cwd"] == str(tmp_path.resolve())


def test_timeout_terminates_process_and_records_partial_output(tmp_path):
    process = TimeoutProcess(stdout=b"partial output")
    factory = RecordingFactory(process)
    agent, _ = attached_module(tmp_path, factory, timeout=0.01)
    result = invoke(agent, "long-running")
    assert "timed out" in result.lower()
    assert "partial output" in result
    assert process.terminated or process.killed
    assert agent.state["command_history"] == ["long-running", result]


def test_output_is_bounded_deterministic_and_marks_truncation(tmp_path):
    factory = RecordingFactory(FakeProcess(b"A" * 15_000, b"B" * 15_000))
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, "noisy-command")
    marker = "\n[Output truncated; captured-output limit is 20000 characters.]"
    assert result.endswith(marker)
    content = result.split("stdout:\n", 1)[1].split("\nstderr:\n", 1)
    captured = content[0] + content[1]
    assert len(captured) <= 20_000
    assert len(captured) == 20_000
    assert captured.startswith("A" * 100)
    assert agent.state["command_history"][1] == result
    assert len(agent.state["command_history"][1]) < 20_200


def test_exact_output_boundary_is_not_marked_truncated(tmp_path):
    factory = RecordingFactory(FakeProcess(b"X" * 20_000, b""))
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, "boundary-command")
    assert "exit status 0" in result
    assert "[Output truncated" not in result
    assert len(result.split("stdout:\\n", 1)[1].split("\\nstderr:\\n", 1)[0]) == 20_000


def test_multibyte_output_remains_within_character_budget_and_reports_truncation(tmp_path):
    factory = RecordingFactory(FakeProcess("é".encode("utf-8") * 12_000, b"Z" * 8_000))
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, "multibyte-command")
    output = result.split("stdout:\\n", 1)[1].split("\\nstderr:\\n", 1)
    included = output[0] + output[1]
    assert len(included) <= 20_000
    assert "[Output truncated;" in result
    assert agent.state["command_history"][1] == result


def test_invalid_utf8_output_is_decoded_with_replacement(tmp_path):
    factory = RecordingFactory(FakeProcess(b"bad-\xff-byte"))
    agent, _ = attached_module(tmp_path, factory)
    result = invoke(agent, "output-command")
    assert "bad-\ufffd-byte" in result


@pytest.mark.parametrize("timeout", [0, -1, 60.0001, float("nan"), float("inf"), True, "1"])
def test_invalid_timeout_config_is_rejected_at_construction(tmp_path, timeout):
    with pytest.raises(ValueError):
        CommandLineModule(tmp_path, timeout=timeout)


@pytest.mark.parametrize("timeout", [0.0001, 1, 30, 60])
def test_valid_timeout_config_is_preserved(tmp_path, timeout):
    module = CommandLineModule(tmp_path, timeout=timeout)
    agent = Agent()
    module.apply_to(agent)
    assert agent._command_line_timeout == float(timeout)


def test_history_retains_newest_100_complete_pairs_for_mixed_attempts(tmp_path):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    for index in range(115):
        command = "rm forbidden" if index % 3 == 0 else f"echo attempt-{index}"
        invoke(agent, command)
    history = agent.state["command_history"]
    assert len(history) == 200
    assert len(history) % 2 == 0
    assert history[0] == "echo attempt-15"
    assert history[-2] == "echo attempt-114"
    assert all(isinstance(item, str) for item in history)
    assert len(factory.calls) == 76


def test_python_logs_exclude_command_output_environment_and_workspace(tmp_path, caplog, monkeypatch):
    secret = "LOG_SECRET_7331"
    command = "echo COMMAND_PRIVATE_7331"
    output = "OUTPUT_PRIVATE_7331"
    monkeypatch.setenv(secret, "ENV_PRIVATE_7331")
    factory = RecordingFactory(FakeProcess(output.encode()))
    agent, _ = attached_module(tmp_path, factory)
    with caplog.at_level(logging.DEBUG, logger="launch"):
        result = invoke(agent, command)
    assert output in result
    messages = "\n".join(record.getMessage() for record in caplog.records)
    for sensitive in (secret, "ENV_PRIVATE_7331", command, output, str(tmp_path)):
        assert sensitive not in messages
    assert agent.state["command_history"] == [command, result]


def test_detected_path_and_policy_error_text_does_not_echo_submitted_command(tmp_path):
    factory = RecordingFactory()
    agent, _ = attached_module(tmp_path, factory)
    private_command = "rm PRIVATE_TARGET_7331"
    result = invoke(agent, private_command)
    assert "rejected" in result.lower()
    assert "PRIVATE_TARGET_7331" not in result
    assert agent.state["command_history"][0] == private_command
