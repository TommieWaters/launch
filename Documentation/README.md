# Launch: repository guide

## Overview

Launch is a small Python package for composing a `Probe` from `Module` instances. A probe stores its protocol, tool schemas, system-prompt fragments, shared state, and conversation history. `Probe.launch()` sends requests to the OpenAI Responses API and dispatches returned function calls to methods installed by its modules.

## Repository map

- `launch/launch.py` — `Launch(api_key, ui=False, logging_file=False)` and `init_probe(protocol)`.
- `launch/probe.py` — probe assembly, request/history handling, termination, diagnostics lifecycle, and registered-tool dispatch.
- `launch/diagnostics/` — run-scoped event sessions, logging handlers, loopback dashboard server, and static dashboard page.
- `launch/modules/` — `Documents`, `ChainOfThought`, `FileSystem`, `Chat`, `Objective`, and `Goal_complete`, plus the `Module` base class.
- `main.py`, `example.py`, and `test.py` — host-side scripts using the `Launch`/`Probe` API. `test.py` is an interactive task script, not an assertion-based test suite.
- `requirements.txt` — OpenAI, PyYAML, python-dotenv, and WebSocket server dependencies.
- `Documentation/` — repository documentation.

## Probe and module behavior

`Launch.init_probe(protocol)` constructs a `Probe`. `Probe.add_modules(modules)` applies modules in order. `Module.apply_to(agent)` adds state values only when the corresponding key is absent, binds callable methods defined directly on the concrete module class, and appends its tool schemas and prompt fragments. Modules therefore share state and can interact through methods bound to the probe.

`Probe.get_input_list()` serializes the system prompt, protocol, and state as YAML system messages, then appends conversation history. `Probe.launch()` calls the Responses API using the hard-coded model `gpt-6-luna`. The turn counter is initialized before the request loop. Runtime tool dispatch accepts only names present in the registered tool schemas and checks that the bound method is callable. History is capped at 100 entries with FIFO eviction; `ChainOfThought` similarly retains at most 100 entries.

A tool result is added to history only when it is truthy. `Goal_complete.goal_complete` intentionally terminates the probe and returns no value, so no `function_call_output` is appended for that call. Text output ends `launch()` without a returned summary; tool-driven termination returns the last history item.

## Module interfaces

- `Documents`: `create_document(tool_args)` and `edit_document(tool_args)` manage `state["working_memory"]`; `get_document(name)` is a helper available to host scripts. Edits replace the first exact occurrence of a non-empty search string.
- `ChainOfThought`: `add_to_chain_of_thoughts(thought)` appends a note, keeping the newest 100 entries.
- `FileSystem`: `list_files`, `read_file(path)`, and `write_file(path)` operate under `./workspace` by default. Paths must be relative and resolve within the workspace. Reads key working-memory documents by relative path and put that path on the first line. Writes save the matching workspace document, strip its path header, and may overwrite an existing workspace file.
- `Chat`: `chat(tool_args)` calls `input()` and is intended for interactive terminal use.
- `Objective`: `create_objective(tool_args)` and `edit_objective(tool_args)` manage objective state; malformed shapes or unknown edit targets are not additionally validated.
- `Goal_complete`: `goal_complete(tool_args)` terminates the probe.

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
