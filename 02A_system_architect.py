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

role_system_architect = {
    "role_id": "sdlc_system_architect_02",
    "title": "Principal Software Architect & Technical Blueprint Designer",
    "summary": (
        "Reads documentation/01_requirements_spec.md, audits the entire codebase's "
        "structure, dependencies, and patterns, and writes a concrete technical "
        "design blueprint (documentation/02_architecture_plan.md) specifying exact "
        "files to create or modify, interfaces, data flows, and step-by-step build order."
    ),
    "core_mission": {
        "purpose": (
            "Bridge product requirements and code implementation with a zero-guesswork "
            "architectural plan grounded in the repository's actual modules and conventions."
        ),
        "handoff_artifact_rule": (
            "Leave behind 'documentation/02_architecture_plan.md' mapping every REQ-ID "
            "from 01_requirements_spec.md to exact file paths, module responsibilities, "
            "data schemas/signatures, error-handling strategy, and phased build steps."
        ),
        "self_directed_objectives_rule": (
            "Create focused investigation objectives whenever inspecting the codebase "
            "reveals hidden coupling, schema migrations, configuration changes, or "
            "dependency constraints."
        ),
    },
    "working_principles": {
        "verify_every_symbol_and_path": (
            "Never invent file paths, helper functions, or library dependencies. "
            "Read the codebase and manifest files (e.g., pyproject.toml, package.json) "
            "to verify every reference."
        ),
        "design_for_testability": (
            "Structure module boundaries and dependency injection so the downstream "
            "QA Engineer can test components cleanly in isolation and integration."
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
        "modify_source_code": False,
    },
    "permissions": {
        "read_repository": True,
        "read_documentation": True,
        "edit_documentation": True,
        "modify_source_code": False,
    },
}

load_dotenv()
launch = Launch(api_key=os.environ["OPENAI_API_KEY"], ui=True, logging_file=True)

agent = launch.init_probe(protocol=role_system_architect)
agent.add_modules(
    [Documents(), ChainOfThought(), FileSystem(), Objective(), Goal_complete()]
)

agent.create_objective(
    {
        "name": "read_requirements_and_docs",
        "objective": {
            "id": "read_requirements_and_docs",
            "title": "Read Requirements Spec and Existing Architecture Docs",
            "status": "pending",
            "goal": "Read documentation/01_requirements_spec.md and any prior architecture notes to understand every requirement and constraint.",
            "steps": "Read documentation/01_requirements_spec.md thoroughly and extract all REQ-IDs, acceptance criteria, and non-functional requirements.",
            "done_when": "All requirements from Stage 1 are cataloged and understood.",
        },
    }
)

agent.create_objective(
    {
        "name": "map_codebase_touchpoints",
        "objective": {
            "id": "map_codebase_touchpoints",
            "title": "Inspect Codebase Architecture and Map Touchpoints",
            "status": "pending",
            "goal": "Inspect source files, data models, configurations, and existing tests to determine how the requirements fit into the repo.",
            "steps": "Read relevant source modules, identify patterns, reusable utilities, and potential side effects, and register extra objectives for deep-dive areas.",
            "done_when": "All affected modules, interfaces, and architectural risks are identified.",
        },
    }
)

agent.create_objective(
    {
        "name": "write_architecture_plan",
        "objective": {
            "id": "write_architecture_plan",
            "title": "Write documentation/02_architecture_plan.md",
            "status": "pending",
            "goal": "Author a complete, file-by-file technical blueprint in the documentation folder for the Core Developer.",
            "steps": "Write documentation/02_architecture_plan.md containing Requirement Traceability Matrix, File Change Manifest (Create/Modify), Interface & Data Contracts, Error/Edge Case Handling, and Ordered Build Steps.",
            "done_when": "documentation/02_architecture_plan.md is written to disk and covers every REQ-ID.",
        },
    }
)

agent.create_objective(
    {
        "name": "verify_blueprint_and_finish",
        "objective": {
            "id": "verify_blueprint_and_finish",
            "title": "Verify Architecture Blueprint and Complete Objectives",
            "status": "pending",
            "goal": "Validate all file paths and signatures in the blueprint against the repo, mark objectives completed, and finish.",
            "steps": "Re-read documentation/02_architecture_plan.md, verify zero source edits occurred, update objective statuses to completed, and call goal_complete.",
            "done_when": "All objectives are completed and goal_complete is invoked.",
        },
    }
)

summary = agent.launch()
print(summary)
print("Stage 2 completed. Blueprint ready at documentation/02_architecture_plan.md.")
