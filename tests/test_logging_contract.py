"""Regression tests for privacy-safe logging and preserved tool behavior.

Run with pytest from the repository root. These tests intentionally assert
failure-boundary logging requirements in addition to behavior: missing logs are
expected to expose current implementation defects until production changes are
separately authorized.
"""

import builtins
import logging

import pytest

from launch.diagnostics.logging_bridge import WebSocketLogHandler, configure_run_logging
from launch.diagnostics.session import DiagnosticSession, active_session
from launch.modules import ChainOfThought, Chat, Documents, FileSystem, Objective
from launch.modules.module import Module
from launch.probe import Probe


SENTINEL = "PRIVATE_SENTINEL_9f3c"


@pytest.fixture
def captured_logs(caplog):
    caplog.set_level(logging.DEBUG, logger="launch")
    return caplog


def messages(caplog):
    return [record.getMessage() for record in caplog.records if record.name.startswith("launch")]


def assert_private(caplog, *values):
    rendered = "\n".join(messages(caplog))
    for value in values:
        assert value not in rendered


def test_objective_operations_hide_user_values_and_preserve_state(captured_logs):
    module = Objective()
    objective = {"task": SENTINEL}
    assert module.create_objective({"name": SENTINEL, "objective": objective}) == "[CREATE OBJECTIVE]"
    assert module.edit_objective({"name": SENTINEL, "property": SENTINEL, "value": SENTINEL}) == "[EDIT OBJECTIVE]"
    assert module.state["objectives"][SENTINEL][SENTINEL] == SENTINEL
    assert_private(captured_logs, SENTINEL)
    assert any("Objective created" in message and "value_type=dict" in message for message in messages(captured_logs))
    assert any("Objective edited" in message and "value_type=str" in message for message in messages(captured_logs))


def test_document_create_and_edit_hide_names_and_contents(captured_logs):
    docs = Documents()
    created = docs.create_document({"title": SENTINEL, "content": f"first line\n{SENTINEL}"})
    assert SENTINEL in created  # Tool return text remains outside Python-log policy.
    assert docs.state["working_memory"][SENTINEL] == f"first line\n{SENTINEL}"
    result = docs.edit_document({"title": SENTINEL, "search": SENTINEL, "replace": "replacement-private"})
    assert "updated" in result
    assert docs.state["working_memory"][SENTINEL] == "first line\nreplacement-private"
    assert_private(captured_logs, SENTINEL, "replacement-private")
    assert any("Document created" in message and "char_count=" in message for message in messages(captured_logs))
    assert any("Document edited" in message and "match_count=1" in message for message in messages(captured_logs))


def test_document_miss_and_invalid_input_are_handled_without_content_logs(captured_logs):
    docs = Documents()
    assert "does not exist" in docs.edit_document({"title": SENTINEL, "search": "x", "replace": "y"})
    docs.create_document({"title": "safe-title", "content": "safe body"})
    assert "must be a non-empty" in docs.edit_document({"title": "safe-title", "search": "", "replace": "x"})
    assert "no exact match" in docs.edit_document({"title": "safe-title", "search": SENTINEL, "replace": "private-replacement"}).lower()
    assert_private(captured_logs, SENTINEL, "private-replacement")
    assert any("outcome=not_found" in message for message in messages(captured_logs))
    assert any("outcome=invalid_input" in message for message in messages(captured_logs))
    assert any("outcome=no_match" in message for message in messages(captured_logs))


def test_chain_of_thought_keeps_return_contract_without_logging_thought(captured_logs):
    module = ChainOfThought()
    assert module.add_to_chain_of_thoughts(SENTINEL) == f"Chain of thoughts updated: {SENTINEL}"
    for index in range(101):
        module.add_to_chain_of_thoughts(f"thought-{index}")
    assert len(module.state["chain_of_thoughts"]) == 100
    assert module.state["chain_of_thoughts"][-1] == "thought-100"
    assert_private(captured_logs, SENTINEL, "thought-100")
    assert any("entry_count=100" in message and "entry_limit=100" in message for message in messages(captured_logs))


def test_chat_hides_prompt_and_reply_and_propagates_input_errors(monkeypatch, captured_logs):
    chat = Chat()
    monkeypatch.setattr(builtins, "input", lambda prompt: f"reply-{SENTINEL}")
    assert chat.chat({"chat": f"prompt-{SENTINEL}"}) == f"reply-{SENTINEL}"
    assert_private(captured_logs, SENTINEL)

    def fail_input(_prompt):
        raise EOFError(f"input failed-{SENTINEL}")

    monkeypatch.setattr(builtins, "input", fail_input)
    with pytest.raises(EOFError, match="input failed"):
        chat.chat({"chat": f"prompt-{SENTINEL}"})
    assert_private(captured_logs, SENTINEL)
    assert any("Chat interaction failed" in message and "error_type=EOFError" in message for message in messages(captured_logs))


def test_filesystem_happy_paths_keep_raw_values_out_of_logs(tmp_path, captured_logs):
    filesystem = FileSystem(tmp_path)
    filesystem.state = {"working_memory": {}}
    filesystem.state["working_memory"]["entry.txt"] = f"entry.txt\n{SENTINEL}"
    assert "Wrote workspace file" in filesystem.write_file({"path": "entry.txt"})
    assert (tmp_path / "entry.txt").read_text(encoding="utf-8") == SENTINEL
    loaded = filesystem.read_file({"path": "entry.txt"})
    assert "Loaded" in loaded
    assert filesystem.state["working_memory"]["entry.txt"].endswith(SENTINEL)
    listing = filesystem.list_files()
    assert "entry.txt" in listing
    assert_private(captured_logs, SENTINEL, str(tmp_path), "entry.txt")
    assert any("Workspace file written" in message and "char_count=" in message for message in messages(captured_logs))
    assert any("Workspace file read" in message and "char_count=" in message for message in messages(captured_logs))
    assert any("Workspace listed" in message and "file_count=1" in message for message in messages(captured_logs))


def test_filesystem_read_failure_return_and_log_are_privacy_safe(tmp_path, captured_logs):
    filesystem = FileSystem(tmp_path)
    result = filesystem.read_file({"path": "missing-private-name.txt"})
    assert "does not exist" in result
    assert_private(captured_logs, "missing-private-name.txt", str(tmp_path))
    assert any("outcome=not_found" in message for message in messages(captured_logs))


def test_filesystem_write_failure_emits_failure_boundary(tmp_path, captured_logs):
    filesystem = FileSystem(tmp_path)
    filesystem.state = {"working_memory": {}}
    with pytest.raises(KeyError):
        filesystem.write_file({"path": SENTINEL})
    # Expected to fail against current implementation: write_file has no failure log.
    assert any("Workspace file write failed" in message and "error_type=KeyError" in message for message in messages(captured_logs))
    assert_private(captured_logs, SENTINEL, str(tmp_path))


def test_objective_failure_preserves_exception_and_logs_only_category(captured_logs):
    module = Objective()
    with pytest.raises(TypeError):
        module.create_objective({"name": SENTINEL, "objective": object()})
    # Expected to fail against current implementation: parse/validation errors are unlogged.
    assert any("Objective creation failed" in message and "error_type=TypeError" in message for message in messages(captured_logs))
    assert_private(captured_logs, SENTINEL)


class RecordingSession:
    def __init__(self):
        self.snapshots = []

    def emit_snapshot(self, phase, invocation_id, tool_name, probe, error=None):
        self.snapshots.append({
            "phase": phase,
            "call_id": invocation_id,
            "tool_name": tool_name,
            "state": probe.get_input_list(),
            "error": error,
        })


def make_probe(tool_result=None, tool_exception=None):
    probe = Probe.__new__(Probe)
    probe.state = {"private_state": SENTINEL}
    probe.system_prompt = []
    probe.protocol = {}
    probe.history = []
    probe.history_limit = 100
    probe.loop = True
    probe.tool_schema = [{"name": "test_tool"}]

    def tool(_args):
        if tool_exception is not None:
            raise tool_exception
        return tool_result

    probe.test_tool = tool
    return probe


@pytest.mark.parametrize("result", ["ok", None, False, ""])
def test_tool_dispatch_snapshot_order_and_falsey_behavior_are_preserved(result, captured_logs):
    probe = make_probe(tool_result=result)
    session = RecordingSession()
    token = active_session.set(session)
    try:
        if result:
            probe.run_tool("test_tool", {"payload": SENTINEL}, "model-call-id-private")
            assert len(probe.history) == 1
        else:
            with pytest.raises(ValueError, match="must return a truthy result"):
                probe.run_tool("test_tool", {"payload": SENTINEL}, "model-call-id-private")
            assert probe.history == []
    finally:
        active_session.reset(token)
    assert [event["phase"] for event in session.snapshots] == ["before_tool", "after_tool"]
    assert session.snapshots[0]["state"][2]["content"] == "private_state: " + SENTINEL + "\n"
    assert session.snapshots[1]["error"] is None
    assert_private(captured_logs, SENTINEL, "model-call-id-private")
    assert any("Tool dispatch started" in message for message in messages(captured_logs))


def test_tool_exception_snapshot_error_and_exception_identity_are_preserved(captured_logs):
    failure = RuntimeError(f"private failure {SENTINEL}")
    probe = make_probe(tool_exception=failure)
    session = RecordingSession()
    token = active_session.set(session)
    try:
        with pytest.raises(RuntimeError) as raised:
            probe.run_tool("test_tool", {"payload": SENTINEL}, "external-call-id")
    finally:
        active_session.reset(token)
    assert raised.value is failure
    assert [event["phase"] for event in session.snapshots] == ["before_tool", "after_tool"]
    assert session.snapshots[1]["error"] == f"RuntimeError: private failure {SENTINEL}"
    assert_private(captured_logs, SENTINEL, "external-call-id")
    assert any("Tool dispatch failed" in message and "error_type=RuntimeError" in message for message in messages(captured_logs))


def test_module_collision_rejects_without_partial_mutation_and_without_names(captured_logs):
    class ExampleModule(Module):
        state = {SENTINEL: "private"}
        tool_schema = []

        def example_tool(self, _args):
            return "ok"

    class Agent:
        def __init__(self):
            self.state = {SENTINEL: "existing"}
            self.tool_schema = []
            self.system_prompt = []

    agent = Agent()
    with pytest.raises(ValueError, match="Module attachment collision"):
        ExampleModule().apply_to(agent)
    assert agent.state == {SENTINEL: "existing"}
    assert "example_tool" not in vars(agent)
    assert_private(captured_logs, SENTINEL)
    assert any("state_collision_count=1" in message for message in messages(captured_logs))


def test_goal_completion_keeps_implicit_none_and_does_not_log_summary(captured_logs):
    probe = make_probe(tool_result=None)
    probe.loop = True
    probe.terminate = lambda: setattr(probe, "loop", False)
    # Bind the tool method as Probe.run_tool expects a probe method.
    from launch.modules.goal_complete import Goal_complete
    import types
    probe.goal_complete = types.MethodType(Goal_complete.goal_complete, probe)
    probe.tool_schema = [{"name": "goal_complete"}]
    token = active_session.set(None)
    try:
        assert probe.run_tool("goal_complete", {"summary": SENTINEL}, "call") is None
    finally:
        active_session.reset(token)
    assert probe.loop is False
    assert_private(captured_logs, SENTINEL)
    assert any("Goal completion requested" in message for message in messages(captured_logs))


def test_websocket_and_file_log_destinations_share_sanitized_message(tmp_path, monkeypatch):
    session = DiagnosticSession()
    monkeypatch.chdir(tmp_path)
    token = active_session.set(session)
    scope = configure_run_logging(session, ui=True, logging_file=True)
    logger = logging.getLogger("launch.qa_test")
    previous_level = logger.level
    try:
        logger.info("Test operation completed | operation=qa, outcome=success, item_count=%d", 3)
    finally:
        scope.close()
        logger.setLevel(previous_level)
        active_session.reset(token)
    log_events = [event for event in session.events_after(0) if event["type"] == "log"]
    assert len(log_events) == 1
    message = log_events[0]["message"]
    logfile = next((tmp_path / "logs").glob("launch-*.log"))
    file_text = logfile.read_text(encoding="utf-8")
    assert message == "Test operation completed | operation=qa, outcome=success, item_count=3"
    assert message in file_text


def test_log_messages_use_action_first_pipe_delimited_metadata(captured_logs):
    docs = Documents()
    docs.create_document({"title": "title-private", "content": "content-private"})
    malformed = [
        message for message in messages(captured_logs)
        if " | " not in message or "=" not in message.split(" | ", 1)[1]
    ]
    assert not malformed
    assert_private(captured_logs, "title-private", "content-private")


def test_filesystem_empty_listing_returns_empty_message(tmp_path, captured_logs):
    filesystem = FileSystem(tmp_path)
    assert filesystem.list_files() == "Workspace directory is empty."
    assert any("directory_count=0" in message and "file_count=0" in message for message in messages(captured_logs))


def test_probe_plain_text_response_is_not_logged_and_preserves_return(captured_logs):
    from types import SimpleNamespace

    probe = Probe.__new__(Probe)
    probe.loop = True
    probe.history = []
    probe.history_limit = 100
    probe.tool_schema = []
    probe.state = {}
    probe.system_prompt = []
    probe.protocol = {}
    probe.client = SimpleNamespace(responses=SimpleNamespace(create=lambda **_kwargs: SimpleNamespace(
        output_text=f"model-private-{SENTINEL}", output=[]
    )))
    result = probe._launch_loop()
    assert result == "The AI did not follow instructions: it returned plain text instead of invoking a tool."
    assert_private(captured_logs, SENTINEL)
    assert any("response_present=true" in message and "char_count=" in message for message in messages(captured_logs))


def test_probe_model_failure_re_raises_original_exception_without_message_logging(captured_logs):
    failure = RuntimeError(f"api-private-{SENTINEL}")
    probe = Probe.__new__(Probe)
    probe.loop = True
    probe.history = []
    probe.history_limit = 100
    probe.tool_schema = []
    probe.state = {}
    probe.system_prompt = []
    probe.protocol = {}

    def fail_request(**_kwargs):
        raise failure

    from types import SimpleNamespace
    probe.client = SimpleNamespace(responses=SimpleNamespace(create=fail_request))
    with pytest.raises(RuntimeError) as raised:
        probe._launch_loop()
    assert raised.value is failure
    assert_private(captured_logs, SENTINEL)
    assert any("Model request failed" in message and "error_type=RuntimeError" in message for message in messages(captured_logs))


def test_module_attachment_success_copies_schema_and_only_logs_counts(captured_logs):
    class ExampleModule(Module):
        state = {"opaque-state-key": {"secret": SENTINEL}}
        tool_schema = [{"name": "safe_tool", "parameters": {"secret": SENTINEL}}]
        system_prompt = [SENTINEL]

        def safe_tool(self, _args):
            return "ok"

    class Agent:
        def __init__(self):
            self.state = {}
            self.tool_schema = []
            self.system_prompt = []

    agent = Agent()
    ExampleModule().apply_to(agent)
    assert agent.state["opaque-state-key"] == {"secret": SENTINEL}
    assert agent.tool_schema[0]["parameters"]["secret"] == SENTINEL
    assert agent.system_prompt == [SENTINEL]
    assert_private(captured_logs, SENTINEL, "opaque-state-key", "safe_tool")
    assert any("Module attached" in message and "state_count=1" in message and "tool_count=1" in message for message in messages(captured_logs))


def test_dashboard_browser_warning_uses_canonical_metadata_format(monkeypatch, captured_logs):
    import webbrowser
    from launch.diagnostics import server as server_module

    class FakeServer:
        def __init__(self, _session):
            pass

        def start(self):
            return 12345

        def flush(self, timeout=0.3):
            pass

        def close(self, timeout=0.5):
            pass

    monkeypatch.setattr(server_module, "DiagnosticServer", FakeServer)
    monkeypatch.setattr(webbrowser, "open", lambda _url: False)
    probe = Probe.__new__(Probe)
    probe.ui = True
    probe.logging_file = False
    probe._launch_loop = lambda: "finished"
    assert probe.launch() == "finished"
    browser_warning = next(message for message in messages(captured_logs) if "Unable to open diagnostics dashboard" in message)
    assert " | " in browser_warning and "=" in browser_warning.split(" | ", 1)[1]


def test_unregistered_tool_failure_has_metadata_only_dispatch_boundary(captured_logs):
    probe = make_probe(tool_result="ok")
    with pytest.raises(ValueError, match="not registered"):
        probe.run_tool(SENTINEL, {"payload": SENTINEL}, "external-call-id")
    # Expected to fail against current implementation: validation precedes dispatch logging.
    assert any("Tool dispatch failed" in message and "error_type=ValueError" in message for message in messages(captured_logs))
    assert_private(captured_logs, SENTINEL, "external-call-id")
