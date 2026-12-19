import pytest

from launch.modules import Goal_complete, Module


class ProbeStub:
    def __init__(self):
        self.state = {}
        self.tool_schema = []
        self.system_prompt = []
        self.loop = True
        self.terminated = False

    def terminate(self):
        self.terminated = True
        self.loop = False


class ExampleModule(Module):
    tool_schema = [{"name": "example_tool", "type": "function"}]
    system_prompt = ["example instructions"]

    def __init__(self):
        self.state = {"example_state": {"count": 1}}

    def example_tool(self, tool_args):
        return tool_args["value"]


def test_module_attachment_registers_state_method_schema_and_prompt():
    probe = ProbeStub()

    ExampleModule().apply_to(probe)

    assert probe.state == {"example_state": {"count": 1}}
    assert probe.example_tool({"value": "ok"}) == "ok"
    assert probe.tool_schema == [{"name": "example_tool", "type": "function"}]
    assert probe.system_prompt == ["example instructions"]


def test_module_attachment_collision_is_rejected_without_partial_mutation():
    probe = ProbeStub()
    probe.state["example_state"] = "already present"
    probe.tool_schema.append({"name": "existing", "type": "function"})
    before_schema = list(probe.tool_schema)
    before_prompt = list(probe.system_prompt)

    with pytest.raises(ValueError, match="state keys"):
        ExampleModule().apply_to(probe)

    assert probe.state == {"example_state": "already present"}
    assert probe.tool_schema == before_schema
    assert probe.system_prompt == before_prompt
    assert not hasattr(probe, "example_tool")


def test_module_instances_own_independent_schema_and_prompt_lists():
    first = ExampleModule()
    second = ExampleModule()

    first.tool_schema[0]["name"] = "changed"
    first.system_prompt.append("extra")

    assert second.tool_schema == [{"name": "example_tool", "type": "function"}]
    assert second.system_prompt == ["example instructions"]


def test_goal_complete_terminates_attached_probe():
    probe = ProbeStub()
    Goal_complete().apply_to(probe)

    result = probe.goal_complete({"summary": "all done"})

    assert result is None
    assert probe.terminated is True
    assert probe.loop is False
