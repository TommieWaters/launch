# Launch: repository guide

## Overview

Launch is a small Python package for composing a `Probe` from `Module` instances. A probe stores its protocol, tool schemas, system-prompt fragments, shared state, and conversation history. `Probe.launch()` sends requests to the OpenAI Responses API and dispatches returned function calls to methods installed by its modules.

## Quick start

From the repository root, install the dependencies with `python -m pip install -r requirements.txt` and set `OPENAI_API_KEY` in the environment. The project has no package-install metadata, so run scripts from the checkout root (or put it on `PYTHONPATH`). A minimal probe can be assembled like this:

```python
import os

from launch import Launch
from launch.modules import Goal_complete, Objective

launch = Launch(api_key=os.environ["OPENAI_API_KEY"])
probe = launch.init_probe(protocol={"role": "Complete the assigned task using tools."})
probe.add_modules([Objective(), Goal_complete()])
probe.create_objective({"name": "demo", "objective": "Prepare a brief greeting."})
result = probe.launch()
print(result)
```

Running a probe requires a valid OpenAI API key and network access.

## Repository map

- `launch/launch.py` — `Launch(api_key, ui=False, logging_file=False)` and `init_probe(protocol)`.
- `launch/probe.py` — probe assembly, request/history handling, termination, diagnostics lifecycle, and registered-tool dispatch.
- `launch/diagnostics/` — run-scoped event sessions, logging handlers, loopback dashboard server, and static dashboard page.
- `launch/modules/` — `Documents`, `ChainOfThought`, `FileSystem`, `CommandLineModule`, `Chat`, `Objective`, and `Goal_complete`, plus the `Module` base class.
- `main.py`, `example.py`, and `test.py` — host-side scripts using the `Launch`/`Probe` API. `test.py` is an interactive task script, not an assertion-based test suite.
- `requirements.txt` — OpenAI, PyYAML, python-dotenv, and WebSocket server dependencies.
- `documentation/README.md` — the current repository guide. The documentation folder contains no other documentation files in this checkout.

## Probe and module behavior

`Launch.init_probe(protocol)` constructs a `Probe`. `Probe.add_modules(modules)` applies modules in order. `Module.apply_to(agent)` validates all proposed state keys, callable method names, and tool-schema names before mutating the probe; any collision with existing probe/module members or schemas raises `ValueError`. Concrete module methods are bound directly onto the probe. Each module instance owns deep-copied `tool_schema` and `system_prompt` lists, while its state is installed on the probe and shared with other modules there.

`Probe.get_input_list()` serializes the system prompt, protocol, and state as YAML system messages, then appends conversation history. `Probe.launch()` calls the Responses API using the hard-coded model `gpt-6-luna`. History is capped at 100 raw input items. Eviction removes oldest items until the limit is met and removes a matching `function_call` / `function_call_output` partner whenever one exists, so compaction never leaves half of a tool exchange. `ChainOfThought` similarly retains at most 100 entries.

Runtime dispatch accepts only names present in registered tool schemas and checks that the bound method is callable. Non-function response output items are skipped with a warning. Tool exceptions propagate immediately rather than allowing a later request with an unanswered call. Every non-terminating tool must return a truthy result, which is serialized into a matching `function_call_output`; only the terminating `goal_complete` tool may return a falsey result, and its call has no output item. Unexpected plain-text model output terminates `launch()` and returns a message explaining that the AI did not follow instructions. Normal tool-driven termination returns the final tool-call history item, which carries the completion summary.

## Module interfaces

- `Documents`: `state["working_memory"]` is a list of records shaped as `{ "name": str, "contents": str, "path": str | None }`. `name` is the unique document identity, and `path` is optional filesystem metadata (it is never embedded in or inferred from content). `create_document` accepts `title`, `content`, and optional nullable `path`; creating a document without `path` is valid. Recreating a name updates its content; an omitted path preserves existing metadata, while explicit `path: null` clears it. `edit_document` replaces the first exact occurrence of a non-empty search string in content and leaves path metadata unchanged. `get_document(name)` remains a host-side helper returning content as before. Code that directly treated working memory as a name-to-content dictionary must migrate to the list of records.
- `ChainOfThought`: `add_to_chain_of_thoughts(thought)` appends a note, keeping the newest 100 entries.
- `FileSystem`: `list_files`, `read_file(path)`, and `write_file(path)` operate under `./workspace` by default. Paths must be relative and resolve within the workspace. `read_file(path)` stores the file's exact contents in a document and records the workspace-relative path in that record's separate `path` field. `write_file(path)` selects the unique document whose explicit path metadata matches the requested relative path and writes its content unchanged; a document without path metadata cannot be written, and duplicate matching paths are rejected as ambiguous. The path argument is a selector/destination, not a document name or an instruction to inspect content. Reads and writes reject absolute paths and paths resolving outside the workspace. Existing workspace files may be overwritten. Recursive listing displays symlink entries but never follows or recurses into them, regardless of whether their targets are inside or outside the workspace.
- `CommandLineModule`: explicitly attach with `probe.add_modules([CommandLineModule(...)])` to register `run_command`. Its constructor accepts `workspace_root=None` (default `./workspace`), optional `venv_path=None`, optional `timeout=None` (a finite positive value when set), and an optional `popen_factory` test seam. On POSIX it launches `/bin/bash` (or `/bin/sh`) with `-c`; on Windows it launches `cmd.exe /c`. Thus shell syntax such as pipes, chaining, and redirection is accepted, and outbound network access is not blocked. The child working directory (including optional `cwd`) is resolved within the configured workspace, but command text is not sandboxed to that directory. The environment includes the host `PATH` (with a discovered or explicitly configured virtual environment prepended when applicable), locale values, and `GIT_PAGER`; Windows also receives `SystemRoot` when present. A configured timeout and captured output are bounded; with the default `timeout=None`, no execution timeout is applied. Output is capped at 20,000 characters, and shared state retains at most 100 command/result history pairs. Best-effort screening rejects selected destructive, privilege/identity-change, `find -delete`, and destructive `git clean` forms; this is not comprehensive command parsing or an OS sandbox. An allowed command can execute code and access files, network, and other resources available to the host identity. Use least privilege and an external OS/container sandbox for hard isolation. Command text and captured results are stored in probe state and may appear in opt-in diagnostic snapshots; treat both state and diagnostic artifacts as sensitive.
- `Chat`: `chat(tool_args)` calls `input()` and is intended for interactive terminal use.
- `Objective`: `create_objective(tool_args)` and `edit_objective(tool_args)` manage objective state; malformed shapes or unknown edit targets are not additionally validated.
- `Goal_complete`: `goal_complete(tool_args)` terminates the probe.

## Command-line module example

Command execution is opt-in; existing probes do not receive this tool unless the host attaches the module:

```python
from launch.modules import CommandLineModule

probe.add_modules([
    CommandLineModule(workspace_root="./workspace", timeout=30)
])
```

`run_command` accepts shell command text (for example, `python --version && git status --short`) and runs non-interactively with stdin disabled. `timeout` is optional; if omitted, no execution timeout is applied. The optional `cwd` argument must resolve within the configured workspace, but this is only a working-directory choice, not a filesystem sandbox. The module allows shell syntax and network access. Its static screening only catches selected recognizable destructive or privilege-related command forms and is not comprehensive. Do not run untrusted commands under a privileged account; use an external OS/container sandbox for hard isolation. Command text and captured output are retained in probe state and may appear in opt-in diagnostic snapshots; treat these artifacts as sensitive.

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

The package does not provide a scheduler or coordination for concurrent probe runs; each diagnostics session is scoped to a `Probe.launch()` invocation. Install the dashboard dependency with `python -m pip install -r requirements.txt` (`websockets>=15.0`).
