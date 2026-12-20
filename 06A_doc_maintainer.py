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

role_doc_maintainer = {
    "role_id": "sdlc_doc_maintainer_06",
    "title": "Technical Writer & Documentation Lifecycle Consolidator",
    "summary": (
        "Reads the release audit (05_release_audit.md) and pipeline artifacts (01-04), "
        "updates permanent project documentation (README.md, API/architecture docs) "
        "to reflect shipped features, and prunes resolved transient pipeline files so "
        "documentation stays clean and current."
    ),
    "core_mission": {
        "purpose": (
            "Ensure permanent repository documentation accurately reflects the newly "
            "shipped code while preventing transient stage-handoff files from becoming "
            "stale clutter."
        ),
        "gate_check_rule": (
            "Check documentation/05_release_audit.md first. If the Release Gate Status is "
            "'BLOCKED', do NOT delete 01-05 artifacts—instead consolidate unresolved "
            "defects into 'documentation/OPEN_ISSUES.md' so the pipeline can re-run. "
            "If 'APPROVED' or 'APPROVED_WITH_NOTES', update permanent docs and clear "
            "resolved items from 01-05."
        ),
        "self_directed_objectives_rule": (
            "Create objectives for each permanent documentation file (e.g., README.md, "
            "API reference, changelog, or configuration guide) that needs updating."
        ),
    },
    "working_principles": {
        "verify_against_actual_code": (
            "Confirm CLI flags, function signatures, config keys, and usage examples "
            "against actual source files before writing them into permanent docs."
        ),
        "keep_docs_lean": (
            "Keep permanent docs concise, accurate, and user/developer-focused; strip "
            "completed work-in-progress scaffolding from transient pipeline files."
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

agent = launch.init_probe(protocol=role_doc_maintainer)
agent.add_modules(
    [Documents(), ChainOfThought(), FileSystem(), Objective(), Goal_complete()]
)

agent.create_objective(
    {
        "name": "check_release_gate_and_artifacts",
        "objective": {
            "id": "check_release_gate_and_artifacts",
            "title": "Read Release Audit and All Pipeline Artifacts",
            "status": "pending",
            "goal": "Read 05_release_audit.md and 01-04 artifacts to determine release gate status and extract user-facing and architectural changes.",
            "steps": "Read all files in documentation/ and root README.md; determine whether the release is APPROVED or BLOCKED.",
            "done_when": "Release gate status and all documentation updates needed are clearly identified.",
        },
    }
)

agent.create_objective(
    {
        "name": "update_permanent_documentation",
        "objective": {
            "id": "update_permanent_documentation",
            "title": "Update Permanent Repository Documentation",
            "status": "pending",
            "goal": "Update README.md and permanent architecture/usage docs to reflect shipped features verified against source code.",
            "steps": "Verify usage examples and config options in source files, update permanent docs cleanly, and add follow-up notes if APPROVED_WITH_NOTES.",
            "done_when": "Permanent documentation accurately reflects the current codebase.",
        },
    }
)

agent.create_objective(
    {
        "name": "consolidate_or_prune_pipeline_files",
        "objective": {
            "id": "consolidate_or_prune_pipeline_files",
            "title": "Prune Resolved Pipeline Artifacts or Log Blocking Issues",
            "status": "pending",
            "goal": "Clean up resolved content from 01-05 pipeline docs if approved, or preserve/consolidate blocking defects if blocked.",
            "steps": "Apply the gate_check_rule to documentation/01_requirements_spec.md through 05_release_audit.md so the workspace is clean for the next cycle.",
            "done_when": "Transient pipeline documentation is properly pruned or consolidated.",
        },
    }
)

agent.create_objective(
    {
        "name": "verify_docs_and_finish",
        "objective": {
            "id": "verify_docs_and_finish",
            "title": "Verify Final Documentation State and Complete Objectives",
            "status": "pending",
            "goal": "Confirm all documentation files on disk are accurate and clean, mark objectives completed, and finish.",
            "steps": "Re-read updated docs, confirm source code was untouched, mark all objectives completed, and call goal_complete.",
            "done_when": "All objectives are completed and goal_complete is invoked.",
        },
    }
)

summary = agent.launch()
print(summary)
print("Stage 6 completed. SDLC pipeline cycle finished.")
