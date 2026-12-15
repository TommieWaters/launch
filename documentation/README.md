# Launch: repository guide

## Overview

Launch is a small Python package for composing a `Probe` from `Module` instances. A probe stores its protocol, tool schemas, system-prompt fragments, shared state, and conversation history. `Probe.launch()` sends requests to the OpenAI Responses API and dispatches returned function calls to methods installed by its modules.

## Repository map

- `launch/launch.py` — `Launch(api_key, ui=False, logging_file=False)` and `init_probe(protocol)`.
- `launch/probe.py` — probe assembly, request/history handling, termination, diagnostics lifecycle, and registered-tool dispatch.
- `launch/diagnostics/` — run-scoped event sessions, logging handlers, loopback dashboard server, and static dashboard page.
- `launch/modules/` — `Documents`, `ChainOfThought`, `FileSystem`, `CommandLineModule`, `Chat`, `Objective`, and `Goal_complete`, plus the `Module` base class.
- `main.py`, `example.py`, and `test.py` — host-side scripts using the `Launch`/`Probe` API. `test.py` is an interactive task script, not an assertion-based test suite.
- `requirements.txt` — OpenAI, PyYAML, python-dotenv, and WebSocket server dependencies.
- `Documentation/` — repository documentation.

## Probe and module behavior

`Launch.init_probe(protocol)` constructs a `Probe`. `Probe.add_modules(modules)` applies modules in order. `Module.apply_to(agent)` validates all proposed state keys, callable method names, and tool-schema names before mutating the probe; any collision with existing probe/module members or schemas raises `ValueError`. Concrete module methods are bound directly onto the probe. Each module instance owns deep-copied `tool_schema` and `system_prompt` lists, while its state is installed on the probe and shared with other modules there.

`Probe.get_input_list()` serializes the system prompt, protocol, and state as YAML system messages, then appends conversation history. `Probe.launch()` calls the Responses API using the hard-coded model `gpt-6-luna`. History is capped at 100 raw input items. Eviction removes oldest items until the limit is met and removes a matching `function_call` / `function_call_output` partner whenever one exists, so compaction never leaves half of a tool exchange. `ChainOfThought` similarly retains at most 100 entries.

Runtime dispatch accepts only names present in registered tool schemas and checks that the bound method is callable. Non-function response output items are skipped with a warning. Tool exceptions propagate immediately rather than allowing a later request with an unanswered call. Every non-terminating tool must return a truthy result, which is serialized into a matching `function_call_output`; only the terminating `goal_complete` tool may return a falsey result, and its call has no output item. Unexpected plain-text model output terminates `launch()` and returns a message explaining that the AI did not follow instructions. Normal tool-driven termination returns the final tool-call history item, which carries the completion summary.

## Module interfaces

- `Documents`: `create_document(tool_args)` and `edit_document(tool_args)` manage `state["working_memory"]`; `get_document(name)` is a helper available to host scripts. Edits replace the first exact occurrence of a non-empty search string.
- `ChainOfThought`: `add_to_chain_of_thoughts(thought)` appends a note, keeping the newest 100 entries.
- `FileSystem`: `list_files`, `read_file(path)`, and `write_file(path)` operate under `./workspace` by default. Paths must be relative and resolve within the workspace. Reads key working-memory documents by relative path and put that path on the first line. Writes save the matching workspace document, strip its path header, and may overwrite an existing workspace file. Recursive listing displays symlink entries but never follows or recurses into them, regardless of whether their targets are inside or outside the workspace.
- `CommandLineModule`: explicitly attach with `probe.add_modules([CommandLineModule(...)])` to register the `run_command` tool. Its constructor accepts `workspace_root=None` (default `./workspace`), a finite timeout from greater than zero through 60 seconds (default 30), and an optional `popen_factory` test seam. Each call parses one command into argv and launches it with `shell=False`, fixed workspace cwd, stdin disabled, a minimal environment (`PATH=os.defpath`, `LANG=C`, `LC_ALL=C`, and on Windows the required `SystemRoot` when present), bounded runtime/output, and at most 100 command/result history pairs in shared state. It screens shell syntax, selected destructive/privilege/network/daemon commands, and detectable paths escaping the resolved workspace. This screening is not an OS sandbox: an allowed executable or project script can still execute code and access resources available to the host identity. Use least privilege and an external OS/container sandbox when hard isolation is required. Command text and captured results are stored in probe state and may appear in opt-in diagnostic snapshots; treat both state and diagnostic artifacts as sensitive. Basic offline command-module checks should use temporary workspace roots and avoid OpenAI credentials or real network access.
- `Chat`: `chat(tool_args)` calls `input()` and is intended for interactive terminal use.
- `Objective`: `create_objective(tool_args)` and `edit_objective(tool_args)` manage objective state; malformed shapes or unknown edit targets are not additionally validated.
- `Goal_complete`: `goal_complete(tool_args)` terminates the probe.

## Command-line module example

Command execution is opt-in; existing probes do not receive this tool unless the host attaches the module:

```python
from launch.modules import CommandLineModule

probe.add_modules([CommandLineModule(workspace_root="./workspace", timeout=30)])
```

`run_command` accepts one executable and ordinary arguments, not a shell script. It rejects shell operators and selected risky command forms, fixes the child working directory to the resolved workspace, disables interactive stdin, and bounds runtime and captured output. Static command/path screening does not sandbox an allowed executable or its descendants. Use an ordinary least-privilege account and an external OS/container sandbox if hard isolation is required. Command arguments and output are retained in probe state and may appear in opt-in diagnostic snapshots; treat these artifacts as sensitive.

## Setup and execution notes

Scripts load `OPENAI_API_KEY` from the process environment, optionally via `python-dotenv`. Install dependencies from `requirements.txt`. The model is not configurable through the inspected `Launch` or `Probe` constructors. API execution requires a valid OpenAI key and network access; `Chat` additionally requires interactive standard input.

No assertion-based automated test suite or CI configuration is present in the repository. The supplied `test.py` is a task script and may make API calls or wait for terminal input.

## Run diagnostics and logging

Diagnostics are opt-in and configured on `Launch`; existing `Launch(api_key)` and `init_probe(protocol)` calls remain valid:

```python
launch = Launch(api_key, ui=True)                    # local live dashboard
launch = Launch(api_key, logging_file=True)           # per-run file logging
launch = Launch(api_key, ui=True, logging_file=True)   # both
```

Both options default to `False`. With both disabled, Launch does not create a log directory, start a server or thread, or open a browser. Existing core and module progress messages are emitted through the `launch` Python logger; default mode remains quiet unless the host application configures logging. Launch installs a package `NullHandler` and does not configure the root logger or add a console handler.

Each diagnostics-enabled `Probe.launch()` invocation receives a unique run ID and sequenced event stream. The UI server binds only to `127.0.0.1` on an operating-system-assigned ephemeral port and opens the dashboard in the default browser after it is ready. It serves a self-contained offline page and streams historical and live log/snapshot events over WebSocket. Browser or dashboard startup failure does not prevent the probe from running. Registered tool calls receive before/after state snapshots, including an after-frame when a tool raises or returns a falsey value.

Snapshots contain the probe's model input, including system prompt, protocol, working memory, history, and potentially user/tool data. Treat them as sensitive. Log records may also include module diagnostic details or previews, so treat diagnostic logs as sensitive. The UI is loopback-only, but other local processes and users with access to the browser/session may inspect the contents. The in-memory replay history is retained for the duration of the run. The built-in dashboard thread inherits the diagnostic context; custom tool-created threads should use `contextvars.copy_context()` when they need log records correlated with the active run/call.

When `logging_file=True`, Launch creates `./logs/` relative to the process's current working directory and writes one UTF-8 log per run (`launch-<run_id>.log`). Logs contain Launch logger records, not arbitrary stdout/stderr. Add `logs/` to the host project's `.gitignore` if file logging is enabled. File logging does not start the dashboard; `ui=True` does not write files unless `logging_file=True` is also set.

A Launch instance runs its probes sequentially within one process. Concurrent usage is expected across separate Python processes. Install the dashboard dependency with `pip install -r requirements.txt` (`websockets>=15.0`).
