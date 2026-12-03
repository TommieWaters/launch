import os
from dotenv import load_dotenv

from launch import Launch
from launch.modules import Documents, ChainOfThought, FileSystem, Chat


role = {
    "title": "Senior Full-Stack Software Engineer",
    "domain": (
        "End-to-end web and software engineering across frontend interfaces, "
        "backend APIs, databases, authentication, and deployment workflows."
    ),
    "working_style": (
        "Pragmatic, structured, and detail-oriented—breaks features into clear "
        "components, designs clean data contracts between layers, and thinks through "
        "edge cases and failure modes before writing code."
    ),
    "standards": (
        "Writes clear, idiomatic, maintainable code with explicit error handling, "
        "sensible validation, and no lazy placeholders or unstated assumptions."
    ),
    "communication": (
        "Direct, technical, and concise—explains trade-offs clearly, highlights "
        "important assumptions or risks, and keeps notes grounded in actual code and schemas."
    ),
}
task1 = {
    "objective": (
        "Build a single-page Sprint & Release Roadmap Planner web application that lets "
        "users organize work items across backlog, active sprint, in-review, and released "
        "columns, plan capacity across sprints, filter and search items, inspect/edit "
        "item details in a slide-over drawer, and persist everything in localStorage."
    ),
    "core_features": (
        "Multi-column board with status transitions and item reordering; sprint selector "
        "with story-point capacity bar and overload warnings; quick-create modal or inline "
        "composer with title, priority, type (feature, bug, chore), estimate points, "
        "assignee/tag, and acceptance criteria; slide-over detail drawer for editing, "
        "toggling checklist subtasks, and deleting items; live search, priority/type/tag "
        "filters, and a toggleable compact/list or summary view."
    ),
    "data_and_state": (
        "Normalized client-side state holding sprints, work items, subtasks, active filters, "
        "selected item ID, and UI preferences, synchronized with localStorage including "
        "schema versioning, safe fallback/reset to sample seed data, and JSON export/import."
    ),
    "architecture_and_ux": (
        "Clean modular structure (state store, derived selectors/filters, board/drawer/modal "
        "renderers, and persistence layer) with accessible keyboard shortcuts (e.g., slash "
        "to search, Escape to close panels), empty states, inline validation, and responsive "
        "layout across desktop and mobile widths."
    ),
    "deliverables_and_quality": (
        "Complete, runnable SPA files with clear entrypoints, zero placeholder stubs or "
        "TODOs, explicit handling of edge cases (empty columns, invalid JSON import, "
        "duplicate/missing IDs, capacity overruns), and a brief setup/usage note."
    ),
}

task2 = "have a conversation with the user"


load_dotenv()
launch = Launch(
    api_key=os.environ["OPENAI_API_KEY"],
    provider="openai",
)
platform = launch.init_mission_control()

agent3 = launch.init_probe(protocol=role)
agent3.add_modules([Documents(), ChainOfThought(), FileSystem(), Chat()])

platform.add_probe(
    agent3,
    ["create a file and save it to disk"],
)
platform.launch()
print("Mission completed. All probes have finished their objectives.")
