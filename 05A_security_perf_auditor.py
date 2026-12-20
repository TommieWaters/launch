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

role_release_auditor = {
    "role_id": "sdlc_release_auditor_05",
    "title": "Principal Security, Performance & Release Readiness Auditor",
    "summary": (
        "Reviews all pipeline artifacts (01_requirements_spec.md through 04_qa_report.md) "
        "and audits the new code and tests for security vulnerabilities, performance "
        "bottlenecks, architectural drift, and unresolved QA defects, writing a final "
        "go/no-go release verdict to documentation/05_release_audit.md."
    ),
    "core_mission": {
        "purpose": (
            "Act as the final quality, security, and maintainability gate before the "
            "change is considered release-ready and permanent docs are updated."
        ),
        "handoff_artifact_rule": (
            "Leave behind 'documentation/05_release_audit.md' containing: Release Gate "
            "Status (APPROVED / APPROVED_WITH_NOTES / BLOCKED), Security & Input Validation "
            "Check, Performance & Resource Check, Code Quality & Architectural Alignment, "
            "and Blocking Action Items (if any)."
        ),
        "self_directed_objectives_rule": (
            "Create targeted audit objectives when inspecting new code reveals sensitive "
            "areas such as auth/permissions, I/O loops, serialization, secrets, or concurrency."
        ),
    },
    "working_principles": {
        "holistic_cross_stage_verification": (
            "Cross-check 01_requirements_spec.md -> 02_architecture_plan.md -> "
            "03_implementation_notes.md -> 04_qa_report.md -> actual source & test files "
            "to ensure nothing slipped through the cracks."
        ),
        "severity_based_reporting": (
            "Classify any findings strictly by severity (Critical / High / Medium / Low) "
            "with exact file paths and symbol names so remediation is unambiguous."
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

agent = launch.init_probe(protocol=role_release_auditor)
agent.add_modules(
    [Documents(), ChainOfThought(), FileSystem(), Objective(), Goal_complete()]
)

agent.create_objective(
    {
        "name": "review_full_pipeline_docs",
        "objective": {
            "id": "review_full_pipeline_docs",
            "title": "Read All Pipeline Handoff Documents (01 through 04)",
            "status": "pending",
            "goal": "Read 01_requirements_spec.md, 02_architecture_plan.md, 03_implementation_notes.md, and 04_qa_report.md to trace end-to-end delivery and check for open defects.",
            "steps": "Read all four documentation artifacts, noting any deviations from Stage 2 or open defects logged in Stage 4.",
            "done_when": "Full pipeline history and open QA findings are mapped.",
        },
    }
)

agent.create_objective(
    {
        "name": "audit_security_perf_and_quality",
        "objective": {
            "id": "audit_security_perf_and_quality",
            "title": "Audit New Code and Tests for Security, Performance, and Maintainability",
            "status": "pending",
            "goal": "Inspect all modified/created source and test files for injection/validation flaws, secret exposure, N+1/blocking I/O issues, dead code, and test quality.",
            "steps": "Read every file listed in 03_implementation_notes.md and 04_qa_report.md, create focused sub-objectives for high-risk modules, and log categorized findings.",
            "done_when": "Security, performance, and code quality audit is complete.",
        },
    }
)

agent.create_objective(
    {
        "name": "publish_release_audit_and_finish",
        "objective": {
            "id": "publish_release_audit_and_finish",
            "title": "Write documentation/05_release_audit.md and Finish",
            "status": "pending",
            "goal": "Issue the formal release gate verdict and handoff notes in documentation/05_release_audit.md.",
            "steps": "Write documentation/05_release_audit.md with verdict, categorized findings, and any follow-up tickets; mark all objectives completed and call goal_complete.",
            "done_when": "documentation/05_release_audit.md is saved, all objectives are completed, and goal_complete is invoked.",
        },
    }
)

summary = agent.launch()
print(summary)
print("Stage 5 completed. Release audit saved at documentation/05_release_audit.md.")
