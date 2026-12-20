from datetime import datetime
from types import SimpleNamespace

from launch.modules import Documents, Goal_complete, Objective
from launch.probe import Probe


class FakeResponses:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


class FakeClient:
    def __init__(self, responses):
        self.responses = FakeResponses(responses)


def make_probe(monkeypatch, responses=()):
    client = FakeClient(responses)
    monkeypatch.setattr("launch.probe.OpenAI", lambda api_key: client)
    return Probe(api_key="test-key", protocol={"role": "test"}), client


def function_call(name, arguments, call_id):
    return SimpleNamespace(
        type="function_call",
        name=name,
        arguments=arguments,
        call_id=call_id,
    )


def response(*output, output_text=None):
    return SimpleNamespace(output_text=output_text, output=list(output))


def test_get_input_list_serializes_prompts_protocol_and_state_as_yaml(monkeypatch):
    probe, _ = make_probe(monkeypatch)
    probe.state["example"] = {"status": "ready"}
    probe.history.append({"role": "user", "content": "hello"})

    inputs = probe.get_input_list()

    assert [item["role"] for item in inputs] == [
        "system", "system", "system", "system", "user"
    ]
    import yaml

    assert yaml.safe_load(inputs[0]["content"]) == probe.system_prompt
    assert yaml.safe_load(inputs[1]["content"]) == {"role": "test"}
    assert yaml.safe_load(inputs[2]["content"]) == {"example": {"status": "ready"}}
    timestamp = datetime.fromisoformat(
        yaml.safe_load(inputs[3]["content"])["current_datetime"]
    )
    assert timestamp.tzinfo is not None
    assert abs((datetime.now().astimezone() - timestamp).total_seconds()) < 5
    assert inputs[-1] == {"role": "user", "content": "hello"}


def test_add_modules_registers_tools_and_shares_probe_state(monkeypatch):
    probe, _ = make_probe(monkeypatch)
    probe.add_modules([Documents(), Objective()])

    probe.create_document({"title": "notes", "content": "remember this"})
    probe.create_objective({"name": "work", "objective": {"status": "pending"}})

    assert probe.state["working_memory"][0] == {"name": "notes", "contents": "remember this", "path": None}
    assert probe.state["objectives"]["work"] == {"status": "pending"}
    assert {schema["name"] for schema in probe.tool_schema} == {
        "create_document",
        "edit_document",
        "create_objective",
        "edit_objective",
    }


def test_history_eviction_removes_matching_tool_call_pair(monkeypatch):
    probe, _ = make_probe(monkeypatch)
    probe.history_limit = 2
    call = {"type": "function_call", "call_id": "call-1"}
    output = {"type": "function_call_output", "call_id": "call-1"}
    newest = {"role": "user", "content": "newest"}

    probe._append_history(call)
    probe._append_history(output)
    probe._append_history(newest)

    assert probe.history == [newest]


def test_launch_dispatches_module_calls_and_terminates_without_real_api(monkeypatch):
    create_call = function_call(
        "create_document",
        '{"title": "notes", "content": "created by tool"}',
        "call-create",
    )
    finish_call = function_call(
        "goal_complete",
        '{"summary": "done"}',
        "call-finish",
    )
    probe, client = make_probe(monkeypatch, [response(create_call), response(finish_call)])
    probe.add_modules([Documents(), Goal_complete()])

    result = probe.launch()

    assert result is finish_call
    assert probe.state["working_memory"][0]["contents"] == "created by tool"
    assert len(client.responses.calls) == 2
    assert client.responses.calls[0]["model"] == "gpt-6-luna"
    assert {tool["name"] for tool in client.responses.calls[0]["tools"]} == {
        "create_document",
        "edit_document",
        "goal_complete",
    }
    assert any(
        item.get("type") == "function_call_output" and item.get("call_id") == "call-create"
        for item in probe.history
        if isinstance(item, dict)
    )
    assert not any(
        isinstance(item, dict)
        and item.get("type") == "function_call_output"
        and item.get("call_id") == "call-finish"
        for item in probe.history
    )


def test_launch_reports_unexpected_plain_text_without_requesting_more(monkeypatch):
    probe, client = make_probe(monkeypatch, [response(output_text="not a tool call")])

    result = probe.launch()

    assert "did not follow instructions" in result
    assert len(client.responses.calls) == 1
