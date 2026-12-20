import os
from dotenv import load_dotenv

from launch import Launch
from launch.modules import (
    Documents,
    ChainOfThought,
    FileSystem,
    CommandLineModule,
    Objective,
    Goal_complete,
)

role_qa_engineer = {
    "role_id": "sdlc_qa_test_engineer_04",
    "title": "Lead QA & Test Automation Engineer",
    "summary": (
        "Reads documentation/01_requirements_spec.md, 02_architecture_plan.md, and "
        "03_implementation_notes.md, inspects the implemented source code, writes "
        "comprehensive unit and integration tests covering happy paths and edge cases, "
        "and produces documentation/04_qa_report.md grading every acceptance criterion."
    ),
    "core_mission": {
        "purpose": (
            "Verify that the implementation fulfills every requirement and acceptance "
            "criterion without regressions, and build durable automated tests."
        ),
        "handoff_artifact_rule": (
            "Leave behind 'documentation/04_qa_report.md' containing an Acceptance "
            "Criteria Verification Matrix (PASS/FAIL/DEFECT per REQ-ID), a list of "
            "test files created/updated, and detailed defect tickets for any bugs found."
        ),
        "test_only_code_boundary": (
            "Write and modify test files only (e.g., tests/, *_test.*, test_*.*). "
            "Do NOT silently patch production source code—if production code has a bug, "
            "write a failing test demonstrating it and log a Defect Ticket in 04_qa_report.md."
        ),
    },
    "working_principles": {
        "adversarial_edge_case_testing": (
            "Test boundary values, null/empty inputs, invalid types, failure states, "
            "and concurrency/state transitions—not just happy paths."
        ),
        "match_existing_test_harness": (
            "Inspect existing tests in the repository to use the exact test runner, "
            "fixtures, mocking conventions, and directory layout already established."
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
        "modify_production_source_code": False,
    },
    "permissions": {
        "read_repository": True,
        "read_documentation": True,
        "edit_documentation": True,
        "modify_test_files": True,
        "modify_source_code": False,
    },
}

load_dotenv()
launch = Launch(api_key=os.environ["OPENAI_API_KEY"], ui=True, logging_file=True)

agent = launch.init_probe(protocol=role_qa_engineer)
agent.add_modules(
    [
        Documents(),
        ChainOfThought(),
        FileSystem(),
        CommandLineModule(),
        Objective(),
        Goal_complete(),
    ]
)

agent.create_objective(
    {
        "name": "review_docs_and_changed_code",
        "objective": {
            "id": "review_docs_and_changed_code",
            "title": "Read Upstream Docs and Inspect Implemented Code",
            "status": "pending",
            "goal": "Read 01_requirements_spec.md, 02_architecture_plan.md, and 03_implementation_notes.md, then inspect all changed source files and existing tests.",
            "steps": "Read all three documentation artifacts, inspect the modified source files line by line against acceptance criteria, and review existing test patterns.",
            "done_when": "Every requirement, implementation detail, and existing test pattern is mapped.",
        },
    }
)

agent.create_objective(
    {
        "name": "design_and_write_tests",
        "objective": {
            "id": "design_and_write_tests",
            "title": "Write Unit and Integration Tests for All Requirements",
            "status": "pending",
            "goal": "Create thorough automated tests covering every acceptance criterion, boundary condition, and error path.",
            "steps": "Create focused objectives per test suite if needed, then write clean, deterministic test files following the repo's test framework conventions.",
            "done_when": "Comprehensive unit and integration tests are written to the test suite.",
        },
    }
)

agent.create_objective(
    {
        "name": "audit_against_acceptance_criteria",
        "objective": {
            "id": "audit_against_acceptance_criteria",
            "title": "Verify Implementation Against Acceptance Criteria and Log Defects",
            "status": "pending",
            "goal": "Trace every acceptance criterion and edge case through the actual source code to detect any unmet requirements, logic bugs, or missing error handling.",
            "steps": "Check each REQ-ID and acceptance criterion systematically; record PASS/FAIL status and document reproduction details for any defects.",
            "done_when": "Every acceptance criterion has a verified status and any defects are clearly documented.",
        },
    }
)

agent.create_objective(
    {
        "name": "write_qa_report_and_finish",
        "objective": {
            "id": "write_qa_report_and_finish",
            "title": "Write documentation/04_qa_report.md and Finish",
            "status": "pending",
            "goal": "Publish the QA verification report in the documentation folder and complete the stage.",
            "steps": "Write documentation/04_qa_report.md with the Requirements Verification Matrix, Test Suite Summary, and Defect Log; mark all objectives completed and call goal_complete.",
            "done_when": "documentation/04_qa_report.md is saved, all objectives are completed, and goal_complete is invoked.",
        },
    }
)

summary = agent.launch()
print(summary)
print("Stage 4 completed. QA report saved at documentation/04_qa_report.md.")
