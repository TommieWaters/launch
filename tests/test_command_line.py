from io import BytesIO
import os
import subprocess

import pytest

from launch.modules import CommandLineModule


class ProbeStub:
    def __init__(self):
        self.state = {}
        self.tool_schema = []
        self.system_prompt = []


def attach_command_line(workspace_root, *, factory, timeout=None, venv_path=None):
    probe = ProbeStub()
    module = CommandLineModule(
        workspace_root=workspace_root,
        timeout=timeout,
        venv_path=venv_path,
        popen_factory=factory,
    )
    module.apply_to(probe)
    return probe


class FakeProcess:
    def __init__(self, stdout=b"", stderr=b"", *, timeout_first_wait=False):
        self.stdout = BytesIO(stdout)
        self.stderr = BytesIO(stderr)
        self.returncode = None
        self.timeout_first_wait = timeout_first_wait
        self.wait_calls = 0
        self.terminated = False
        self.killed = False
        self.pid = None

    def wait(self, timeout=None):
        self.wait_calls += 1
        if self.timeout_first_wait and self.wait_calls == 1:
            raise subprocess.TimeoutExpired("fake", timeout)
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9


class FakePopenFactory:
    def __init__(self, process):
        self.process = process
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        return self.process


def test_run_command_executes_through_fake_process_and_captures_output(tmp_path):
    process = FakeProcess(stdout=b"hello\n", stderr=b"warning\n")
    factory = FakePopenFactory(process)
    probe = attach_command_line(tmp_path, factory=factory)

    result = probe.run_command({"command": "printf hello"})

    assert "Command completed (exit status 0)." in result
    assert "stdout:\nhello\n" in result
    assert "stderr:\nwarning\n" in result
    assert len(factory.calls) == 1
    argv, kwargs = factory.calls[0]
    if os.name == "nt":
        assert argv == ["cmd.exe", "/d", "/s", "/c", "printf hello"]
    else:
        assert argv[-2:] == ["-c", "printf hello"]
    assert kwargs["cwd"] == str(tmp_path)
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["shell"] is False
    assert probe.state["command_history"][-2:] == [
        "printf hello",
        result,
    ]


def test_recognizable_destructive_and_privileged_commands_are_rejected(tmp_path):
    factory = FakePopenFactory(FakeProcess())
    probe = attach_command_line(tmp_path, factory=factory)

    destructive = probe.run_command({"command": "rm file.txt"})
    privileged = probe.run_command({"command": "sudo echo no"})

    assert "Command rejected" in destructive
    assert "Command rejected" in privileged
    assert factory.calls == []


@pytest.mark.parametrize("command", ["", "   ", "echo" + chr(0) + "bad"])
def test_invalid_command_strings_are_rejected_without_starting_process(tmp_path, command):
    factory = FakePopenFactory(FakeProcess())
    probe = attach_command_line(tmp_path, factory=factory)

    result = probe.run_command({"command": command})

    assert "Command rejected" in result
    assert factory.calls == []


def test_cwd_must_resolve_inside_configured_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = FakePopenFactory(FakeProcess())
    probe = attach_command_line(workspace, factory=factory)

    result = probe.run_command({"command": "echo no", "cwd": "../outside"})

    assert "cwd escapes the configured workspace" in result
    assert factory.calls == []


def test_discovered_venv_is_prepended_to_child_path(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    venv_bin = workspace / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").write_text("", encoding="utf-8")
    factory = FakePopenFactory(FakeProcess())
    probe = attach_command_line(workspace, factory=factory)

    probe.run_command({"command": "python --version"})

    _, kwargs = factory.calls[0]
    assert kwargs["env"]["VIRTUAL_ENV"] == str(venv_bin.parent.resolve())
    assert kwargs["env"]["PATH"].split(os.pathsep, 1)[0] == str(venv_bin)


def test_timeout_attempts_process_termination(tmp_path):
    process = FakeProcess(timeout_first_wait=True)
    factory = FakePopenFactory(process)
    probe = attach_command_line(tmp_path, factory=factory, timeout=1)

    result = probe.run_command({"command": "sleep 10"})

    assert "Command timed out" in result
    assert process.terminated is True
    assert process.killed is False


def test_captured_output_is_bounded(tmp_path):
    factory = FakePopenFactory(FakeProcess(stdout=b"x" * 25_000))
    probe = attach_command_line(tmp_path, factory=factory)

    result = probe.run_command({"command": "printf large"})

    assert len(result) < 21_000
    assert "[Output truncated; captured-output limit is 20000 characters.]" in result


def test_command_history_retains_at_most_100_attempt_pairs(tmp_path):
    probe = attach_command_line(tmp_path, factory=FakePopenFactory(FakeProcess()))

    for _ in range(105):
        probe.run_command({"command": "rm forbidden"})

    assert len(probe.state["command_history"]) == 200
