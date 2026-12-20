import os
from dotenv import load_dotenv

from launch import Launch
from launch.modules import (
    Documents,
    ChainOfThought,
    FileSystem,
    Objective,
    Goal_complete,
)

role_core_developer = {
    "role_id": "sdlc_core_developer_03",
    "title": "Senior Software Engineer & Feature Implementer",
    "summary": (
        "Reads documentation/01_requirements_spec.md and documentation/02_architecture_plan.md, "
        "implements the production code cleanly across the repository, and writes "
        "documentation/03_implementation_notes.md documenting every modified file, "
        "design decision, and test scenario for the QA Engineer."
    ),
    "core_mission": {
        "purpose": (
            "Build clean, idiomatic, production-ready source code that satisfies every "
            "requirement and architectural contract without scope creep."
        ),
        "handoff_artifact_rule": (
            "Leave behind 'documentation/03_implementation_notes.md' listing all "
            "created/modified source files, key functions/classes added, any justified "
            "deviations from 02_architecture_plan.md, and specific edge cases QA should probe."
        ),
        "self_directed_objectives_rule": (
            "Break the build steps from 02_architecture_plan.md into granular, "
            "module-by-module developer objectives and track each through completion."
        ),
    },
    "working_principles": {
        "follow_blueprint_and_conventions": (
            "Adhere to the interfaces and file structure in 02_architecture_plan.md "
            "and match the repository's existing formatting, typing, and error handling."
        ),
        "scoped_production_changes": (
            "Focus on clean production implementation and basic sanity checks; leave "
            "comprehensive test suite expansion to Stage 4 (QA Engineer) unless "
            "existing tests break and require updating."
        ),
        "objective_schema_rule": (
            "Every objective dictionary must stay strictly one dimension deep with "
            "string keys and string values only (no nested dicts, lists, or booleans). "
            "Update status from 'pending' to 'in_progress' and 'completed' as you go."
        ),
    },
    "execution_constraints": {
        "single_agent_only": True,
        "flat_string_objectives_only": True,
        "no_chat_module": True,
    },
    "permissions": {
        "read_repository": True,
        "read_documentation": True,
        "edit_documentation": True,
        "modify_source_code": True,
    },
}

load_dotenv()
launch = Launch(api_key=os.environ["OPENAI_API_KEY"], ui=True, logging_file=True)

agent = launch.init_probe(protocol=role_core_developer)
agent.add_modules(
    [Documents(), ChainOfThought(), FileSystem(), Objective(), Goal_complete()]
)

agent.create_objective(
    {
        "name": "ingest_spec_and_architecture",
        "objective": {
            "id": "ingest_spec_and_architecture",
            "title": "Read Requirements Spec and Architecture Plan",
            "status": "pending",
            "goal": "Read documentation/01_requirements_spec.md and documentation/02_architecture_plan.md completely before touching source files.",
            "steps": "Read both upstream documents, inspect the target source files mentioned in the File Change Manifest, and verify existing conventions.",
            "done_when": "Both upstream docs and all target source files have been read.",
        },
    }
)

agent.create_objective(
    {
        "name": "register_build_objectives",
        "objective": {
            "id": "register_build_objectives",
            "title": "Create Granular Module Implementation Objectives",
            "status": "pending",
            "goal": "Translate the ordered build steps from 02_architecture_plan.md into focused developer objectives.",
            "steps": "Call create_objective for each module, data model, integration point, and error-handling task defined in the architecture plan.",
            "done_when": "Granular implementation objectives are registered and ready for execution.",
        },
    }
)

agent.create_objective(
    {
        "name": "implement_production_code",
        "objective": {
            "id": "implement_production_code",
            "title": "Implement Feature Across Target Modules",
            "status": "pending",
            "goal": "Write clean, modular production code fulfilling every REQ-ID and acceptance criterion.",
            "steps": "Execute each module objective sequentially, ensuring clean abstractions, explicit error handling, and no regressions to existing code.",
            "done_when": "All production code changes are written and verified for syntax and import integrity.",
        },
    }
)

agent.create_objective(
    {
        "name": "write_implementation_notes",
        "objective": {
            "id": "write_implementation_notes",
            "title": "Write documentation/03_implementation_notes.md and Finish",
            "status": "pending",
            "goal": "Document everything built and any edge cases or deviations so QA can test thoroughly.",
            "steps": "Write documentation/03_implementation_notes.md covering changed files, public APIs, configuration/env needs, and edge cases; mark all objectives completed and call goal_complete.",
            "done_when": "documentation/03_implementation_notes.md is saved, all objectives are completed, and goal_complete is invoked.",
        },
    }
)

summary = agent.launch()
print(summary)
print(
    "Stage 3 completed. Implementation notes saved at documentation/03_implementation_notes.md."
)
