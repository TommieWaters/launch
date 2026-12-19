import pytest
import yaml

from launch.modules import Objective


def test_create_objective_accepts_mapping_and_yaml_string():
    module = Objective()

    module.create_objective({"name": "mapping", "objective": {"status": "pending"}})
    module.create_objective({"name": "yaml", "objective": "status: in_progress\n"})

    assert module.state["objectives"] == {
        "mapping": {"status": "pending"},
        "yaml": {"status": "in_progress"},
    }


def test_edit_objective_updates_existing_property():
    module = Objective()
    module.create_objective({"name": "suite", "objective": {"status": "pending"}})

    module.edit_objective({"name": "suite", "property": "status", "value": "completed"})

    assert module.state["objectives"]["suite"]["status"] == "completed"


def test_create_objective_propagates_invalid_yaml():
    module = Objective()

    with pytest.raises(yaml.YAMLError):
        module.create_objective({"name": "bad", "objective": "status: [unterminated"})

    assert "bad" not in module.state["objectives"]


def test_edit_objective_unknown_name_raises_without_mutating_state():
    module = Objective()

    with pytest.raises(KeyError):
        module.edit_objective({"name": "missing", "property": "status", "value": "completed"})

    assert module.state["objectives"] == {}
