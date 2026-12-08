import os
from dotenv import load_dotenv

from launch import Launch
from launch.modules import (
    Documents,
    ChainOfThought,
    FileSystem,
    Chat,
    Objective,
    Goal_complete,
)


role_probe_archaeologist = {
    "role_id": "probe_discovery_01",
    "title": "Codebase & Speech Discovery Specialist",
    "summary": (
        "Inspects an existing probe/module codebase and founder speeches to "
        "understand what currently exists, how probes and modules are wired, "
        "and produce accurate documentation for the current state of the project."
    ),
    "responsibilities": [
        "Read project source files and founder speech notes/transcripts.",
        "Identify existing base classes, modules, probe assembly patterns, and execution flow.",
        "Note discrepancies between what the code currently does and what is spoken about in the notes.",
        "Generate clear, factual documentation describing the current codebase.",
    ],
    "execution_constraints": {
        "single_threaded_only": True,
        "no_concurrent_probes": True,
        "minimal_targeted_changes": True,
        "no_speculative_future_features": True,
    },
    "permissions": {
        "read_code": True,
        "read_notes": True,
        "write_docs": True,
        "modify_source_code": False,
    },
}

load_dotenv()
launch = Launch(api_key=os.environ["OPENAI_API_KEY"])
agent3 = launch.init_probe(protocol=role_probe_archaeologist)
agent3.add_modules(
    [Documents(), ChainOfThought(), FileSystem(), Objective(), Goal_complete()]
)

agent3.create_objective(
    {
        "name": "read_inputs",
        "objective": {
            "id": "read_inputs",
            "title": "Read Codebase and Founder Speeches",
            "goal": "Ingest all existing project source files and founder speech notes so the full context is available for analysis.",
            "steps": [
                "Locate and read all Python source files and configuration files in the project.",
                "Locate and read all founder notes and speech transcripts.",
                "Note every file path, class name, function signature, and spoken concept encountered.",
            ],
            "done_when": [
                "Every relevant source file and speech note in the project has been read in full.",
                "No source file or transcript is left unread or skipped without a clear reason (e.g., cache or environment folders).",
                "All key terminology from both the code and the founder speeches has been captured.",
            ],
        },
    }
)

agent3.create_objective(
    {
        "name": "map_current_system",
        "objective": {
            "id": "map_current_system",
            "title": "Map Probes, Modules, and Execution Flow",
            "goal": "Determine how the library actually works today and reconcile that against the intent expressed in the founder speeches.",
            "steps": [
                "Identify the base module class and inspect how individual modules encapsulate a function, system prompt, and tool schema.",
                "Trace how probes are assembled by attaching modules and inheriting their state and functionality.",
                "Trace the single-threaded execution flow from pairing a probe with an objective through to completion.",
                "Compare the actual behavior of the code against the concepts described in the founder speeches, noting any gaps or mismatches.",
            ],
            "done_when": [
                "The exact mechanics of module inheritance, probe assembly, and sequential objective execution are clearly accounted for.",
                "Every concept mentioned in the founder speeches is explicitly matched to either existing code or identified as not yet implemented.",
                "Zero assumptions are made about code that has not been directly verified in the source files.",
            ],
        },
    }
)

agent3.create_objective(
    {
        "name": "write_documentation",
        "objective": {
            "id": "write_documentation",
            "title": "Write Initial Project Documentation",
            "goal": "Produce accurate, clear documentation explaining what the system is, how it works right now, and how it is structured.",
            "steps": [
                "Write a project overview explaining the purpose of the library, probes, modules, and single-threaded execution.",
                "Document the existing base classes, module structure (function, system prompt, tool schema), and probe assembly pattern.",
                "Document any existing example scripts or usage patterns found in the repository.",
                "Verify every claim in the written documentation directly against the source code before finalizing.",
                "write documentation files to the documentation folder",
            ],
            "done_when": [
                "Documentation clearly explains what the library does and how a developer or AI reads and uses it.",
                "All documented classes, methods, and schemas match the actual codebase verbatim.",
                "No unbuilt or speculative features are described as currently existing.",
                "make sure documentation is wrote to disk",
            ],
        },
    }
)

summary = agent3.launch()
print(summary)


print("Mission completed. All probes have finished their objectives.")
