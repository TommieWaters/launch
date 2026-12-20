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

role_requirements_analyst = {
    "role_id": "sdlc_requirements_analyst_01",
    "title": "Product & Requirements Specification Analyst",
    "summary": (
        "Reads raw project briefs, feature requests, and existing documentation "
        "in the documentation folder, inspects the repository to understand current "
        "capabilities, and writes a crisp, unambiguous requirements specification "
        "(documentation/01_requirements_spec.md) for downstream engineering agents."
    ),
    "core_mission": {
        "purpose": (
            "Eliminate ambiguity before architecture or coding begins by defining "
            "exact functional requirements, edge cases, constraints, and testable "
            "acceptance criteria."
        ),
        "handoff_artifact_rule": (
            "Leave behind 'documentation/01_requirements_spec.md' structured with "
            "Problem Statement, User Stories, Functional Requirements, Non-Functional "
            "Constraints, Explicit Out-of-Scope items, and Numbered Acceptance Criteria."
        ),
        "self_directed_objectives_rule": (
            "Create additional objectives if multiple feature briefs, user personas, "
            "or conflicting baseline behaviors are discovered in the repository."
        ),
    },
    "working_principles": {
        "ground_in_current_product": (
            "Inspect existing user-facing entry points, CLI flags, API routes, or UI "
            "in the repo so new requirements align with how the software actually works."
        ),
        "what_not_how": (
            "Specify WHAT the system must do and HOW success is measured, without "
            "dictating internal class names or implementation details (leave that to "
            "the System Architect)."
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

agent = launch.init_probe(protocol=role_requirements_analyst)
agent.add_modules(
    [Documents(), ChainOfThought(), FileSystem(), Objective(), Goal_complete()]
)

agent.create_objective(
    {
        "name": "ingest_briefs_and_existing_docs",
        "objective": {
            "id": "ingest_briefs_and_existing_docs",
            "title": "Read Raw Briefs and Existing Documentation",
            "status": "pending",
            "goal": "Read all files in the documentation folder and README to capture incoming feature requests, bug reports, and product context.",
            "steps": "Scan the documentation folder and root docs, extract all requested behaviors, constraints, and open questions.",
            "done_when": "All existing documentation and raw feature notes have been read and summarized.",
        },
    }
)

agent.create_objective(
    {
        "name": "verify_baseline_capabilities",
        "objective": {
            "id": "verify_baseline_capabilities",
            "title": "Verify Current System Capabilities in Repository",
            "status": "pending",
            "goal": "Inspect the repository's public interfaces and current features so requirements build accurately on what already exists.",
            "steps": "List files in the repo, inspect entry points, schemas, and existing behavior to identify gaps between current state and requested state.",
            "done_when": "Current baseline capabilities and affected user workflows are clearly mapped.",
        },
    }
)

agent.create_objective(
    {
        "name": "author_requirements_spec",
        "objective": {
            "id": "author_requirements_spec",
            "title": "Write documentation/01_requirements_spec.md",
            "status": "pending",
            "goal": "Produce a formal, testable requirements document in the documentation folder for the System Architect and QA Engineer.",
            "steps": "Write documentation/01_requirements_spec.md with numbered requirements (REQ-01, REQ-02...), edge cases, non-functional rules, out-of-scope boundaries, and Given/When/Then acceptance criteria.",
            "done_when": "documentation/01_requirements_spec.md is saved, complete, and verified on disk.",
        },
    }
)

agent.create_objective(
    {
        "name": "complete_requirements_stage",
        "objective": {
            "id": "complete_requirements_stage",
            "title": "Verify Handoff Artifact and Finish",
            "status": "pending",
            "goal": "Confirm no source files were touched, mark all objectives completed, and finish.",
            "steps": "Re-read documentation/01_requirements_spec.md for clarity, update all objective statuses to completed, and invoke goal_complete.",
            "done_when": "All objectives are marked completed and goal_complete is called.",
        },
    }
)

summary = agent.launch()
print(summary)
print("Stage 1 completed. Handoff ready at documentation/01_requirements_spec.md.")
