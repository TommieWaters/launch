# Implementation Guide: Launch Observability, Logging, and Time-Travel Diagnostics

## Purpose and scope

This guide translates `Documentation/implementation plan` into an implementation sequence tied to the current repository. It is an implementation specification, not a report that diagnostics already exist. The feature plan remains authoritative for the v1 event formats and dashboard behavior; this guide calls out places where the present code imposes additional integration work or where the plan needs an explicit engineering choice.

All repository paths below are relative to `launch0.01/`. Only documentation is being authored in this task; implementation must change source/configuration files later, in a separate coding task.

## Verified current state

| Area | Verified behavior | Implementation consequence |
| --- | --- | --- |
| Public API | `launch/launch.py:Launch.__init__(self, api_key)` stores only the key. `Launch.init_probe(protocol)` constructs `Probe(self.api_key, protocol)`. | Add the optional `ui=False` and `logging_file=False` configuration at the `Launch` boundary and forward it to `Probe` (or define an equally clear documented API). Preserve existing `Launch(api_key)` and `init_probe(protocol)` calls. |
| Execution | `launch/probe.py:Probe.launch()` is a synchronous `while self.loop` loop. It gets input, calls the Responses API, processes response items, and returns on output text or termination. | v1 hooks and session management can be synchronous; do not introduce `await` into the existing API. Wrap the entire run lifecycle so all returns and exceptions clean up handlers/server state. |
| Tool dispatcher | `Probe.run_tool(tool_name, tool_args, call_id)` checks registration from `self.tool_schema`, resolves a callable method, invokes it, and appends a truthy result to history. It is the single visible canonical tool invocation point. | Place before/after snapshot hooks around the registered callable invocation in this method. Keep schema validation and existing result/history semantics. An exception thrown by the tool must still produce an after-frame and then propagate to the existing per-item exception handler. |
| Call-level error boundary | In `Probe.launch()`, each output item's history append, JSON argument parse, and `run_tool()` call are inside `try/except Exception`; errors are printed as `[ITEM SKIP/ERR]` and the loop continues. Argument parsing and unregistered-name validation can fail before a callable is invoked. | Define a snapshot pair as applying to actual registered callable invocations. Do not claim frames for invalid JSON, unknown tools, or non-function response items unless the scope is intentionally expanded. Preserve the current outer catch behavior. |
| State creation | `Probe.get_input_list()` builds a new outer input list and fresh system-message dictionaries. Their `content` is YAML text generated from prompts, protocol and `self.state`; history items are appended as existing objects. The method also prints state counts. | Snapshot emission should promptly freeze/serialize its payload, rather than retain a mutable list or history reference. If snapshot schema uses the returned input list, use a serialization-safe copy at emission time; note this call currently has console output and prerequisite-key assumptions. |
| State prerequisites | `get_input_list()` directly indexes `self.state["working_memory"]` and `self.state["chain_of_thoughts"]` to produce its diagnostic print summary. Those keys are created by the `Documents` and `ChainOfThought` modules respectively, not by `Probe.__init__`. | A probe without both modules can currently raise `KeyError` in `get_input_list()`. Diagnostics must not create a new hidden requirement that every probe load both modules: make the state summary tolerant of absent keys, or snapshot an explicitly defined state view without invoking this fragile path. Cover both module-present and module-absent probes. |
| Module wiring | `Module.apply_to()` installs methods, tool schemas and prompts on the probe; modules share `agent.state`. Module order controls state insertion, and existing keys are not overwritten. | Tool hook belongs in `Probe`, not an individual module, so all registered module tools pass through it. Ensure the current bound method and tool schema behavior remains unchanged. |
| Existing output | Core and modules use `print()` for progress and errors; no scoped `logging` calls are present in the inspected files. | The new `launch` logger pipeline will initially carry only new/converted logging records. Decide which current prints, if any, should become logger calls; avoid silently promising capture of stdout/stderr as launch logs. |
| Imports and dependencies | `requirements.txt` lists `openai`, `PyYAML`, and `python-dotenv`. No WebSocket, HTTP server framework, or test framework is listed. | Select and document a WebSocket serving strategy before implementation. The standard library can host HTTP but does not provide a ready-made WebSocket server; hand-rolling RFC 6455 framing is a distinct protocol/security burden. Any new package must be added to dependency metadata. |
| Docs/tests | `Documentation/README.md` is the repository guide. No repository-root `README.md`, `pyproject.toml`, `setup.cfg`, or assertion-based test suite is present in the inspected tree. `test.py` is an interactive/API task script, not a deterministic unit suite. | Put user-facing guidance in `Documentation/README.md`; identify dependency metadata actually used by the project before adding a dependency. Add deterministic tests in a new test location rather than treating `test.py` as a unit suite. |

## Proposed API and ownership boundaries

### Public API

Keep the existing positional `api_key` argument and add keyword-only-compatible optional flags to `Launch`, with defaults `ui=False` and `logging_file=False`. Forward those settings through `Launch.init_probe()` into `Probe`. A diagnostic session and `run_id` should be created per invocation of `Probe.launch()`, not at `Launch` object construction: one `Launch` can create multiple probes, and a probe may be launched again. Preserve current call sites in `main.py`, `example.py`, and `test.py` without requiring changes.

The plan specifies flags on the primary orchestrator/framework constructor. It also permits flags on a run entry point depending on repository structure. This repository has a distinct `Launch` factory and `Probe.launch()` runner; document one canonical configuration source to avoid ambiguous precedence. Recommended v1: flags on `Launch`, copied onto each constructed `Probe`; no per-run override initially.

### Responsibilities and proposed file map

These are proposed new files and edits, not existing paths. The `launch/diagnostics/` package does not exist yet; create it with an `__init__.py` if the implementation chooses package imports.

| File | Proposed responsibility |
| --- | --- |
| `launch/launch.py` | Extend constructor with opt-in settings and forward them to `Probe` through `init_probe`; do not start a server or create a log directory here. |
| `launch/__init__.py` | Configure the `logging.getLogger("launch")` package logger with one idempotently installed `NullHandler` when needed. Never configure the root logger or call `basicConfig()`. |
| `launch/probe.py` | Own the run-scoped diagnostic session context around `Probe.launch()` and the canonical before/after tool dispatch hooks in `Probe.run_tool()`. Keep existing synchronous dispatch and return behavior. |
| `launch/diagnostics/__init__.py` | Export only the internal/public diagnostic interfaces needed by `Launch`/`Probe`; avoid importing browser/server dependencies in silent mode if that would add startup overhead. |
| `launch/diagnostics/session.py` | Own `DiagnosticSession`, run ID, sequence allocation, call IDs, timestamps, immutable JSON-safe event creation, thread-safe history/queue, and `emit_snapshot()`. Define context variables for active run and call. |
| `launch/diagnostics/logging_bridge.py` | Own standard formatter, run-specific file-handler setup/teardown, run-ID filter/routing, and `WebSocketLogHandler` that enqueues events only (no network I/O in `emit`). |
| `launch/diagnostics/server.py` | Own loopback ephemeral HTTP/WebSocket server, dashboard resource serving, replay/live delivery, readiness signaling, and bounded final flush. |
| `launch/diagnostics/static/index.html` | New self-contained offline v1 dashboard, if retained as the plan's chosen asset arrangement. |
| `Documentation/README.md` | Explain opt-in modes, output location, host logging behavior, and recommend adding `logs/` to the host project's `.gitignore`. |
| New deterministic tests (location to choose) | Exercise no-side-effect defaults, handler lifecycle, snapshots, routing, server replay, and UI wire behavior without OpenAI network calls. |

The guide does not recommend adding a console handler: the configuration matrix describes UI, file, or both, and default mode must not attach console/file handlers. UI logs travel to the in-memory event stream; file logs travel only to the per-run file.

## Lifecycle and data flow

1. `Launch` is constructed with disabled-by-default options. Construction/import must not create `logs/`, bind sockets, start threads, or open a browser.
2. `init_probe(protocol)` forwards options to the `Probe` instance while preserving the current API for existing callers.
3. When `Probe.launch()` begins, create a unique run ID/session only if either diagnostics option is enabled. Set run context for the current execution. If file logging is enabled, lazily create `<Path.cwd()>/logs/` and attach that run's file handler. If UI is enabled, initialize the in-memory event recorder/server, wait for server readiness/port assignment, then launch the browser.
4. Existing loop obtains model input and dispatches response items. A registered callable invocation sets a unique `call_id`, emits `before_tool` with a frozen state payload, invokes the method, and emits `after_tool` in `finally` (including a safe error annotation if it raises). Restore call context after dispatch. The tool exception continues to the existing per-item exception handler.
5. Logging records from `launch` and descendants become `log` events when UI is enabled and file records when file logging is enabled. Give logs and snapshots one per-run sequence allocator so their event ordering is deterministic at append time. A queue append must be non-blocking from the agent's perspective; server/network sends happen on background infrastructure.
6. On every exit from `Probe.launch()`—normal return, tool-driven termination, API exception, or other exception—emit `run_finished` if a session was active, perform only the documented bounded UI flush, remove and close this run's exact handlers, shut down owned resources as specified, restore context and any logger-level state, and then preserve the original return value or exception.

### Snapshot capture specifics

- `get_input_list()` is the existing state-to-model-input function but prints and assumes module-provided keys. Decide whether to call it for snapshots. Recommended safer contract: factor a side-effect-free state snapshot accessor that creates JSON-compatible data from the probe's current prompts, protocol, state and history, or adjust `get_input_list()` to tolerate missing module keys before reusing it. Do not duplicate a subtly different serialization contract without tests.
- Capture state at the exact before/after boundary, then immediately convert it to a JSON-safe immutable representation (for example, encode to JSON and retain the encoded bytes/string or deep-copy the normalized structure). Do not retain mutable objects from `Probe.state` or `history` in the event buffer. YAML-produced strings are already immutable, but outer lists/dicts and history objects may not be.
- Define the state schema: the plan shows `state` as a list of role/content messages and says it is `get_input_list()`'s return value. Ensure it is JSON serializable. OpenAI response history items may be SDK model objects; determine whether current history entries are JSON-safe before passing them through. Normalize or explicitly exclude unsupported values rather than allow an encoder exception to interrupt a tool call.
- Snapshot collection/serialization errors must never prevent tool execution or mask a tool exception. Establish whether a failed capture is omitted, or emitted as a bounded `snapshot_error` field/event, and test this behavior.
- `after_tool` should include an error indicator/message only when the tool raised; avoid retaining exception/traceback objects or logging potentially sensitive arguments/results by default. Re-raise the original exception after attempting the after-frame.
- Tool functions may terminate the probe (`Goal_complete.goal_complete()` calls `terminate()` and returns `None`) or return falsey values. Snapshot after-hook must not depend on truthy results or output history insertion.

## Logging isolation, run routing, and cleanup

### Logger setup

- Configure only `logging.getLogger("launch")`; internal modules should use `logging.getLogger(__name__)` for names under `launch.*`.
- Do not modify the root logger, call `logging.basicConfig()`, or set levels/handlers on third-party loggers. Keep package logger propagation behavior compatible with host applications. Confirm with an integration test using a preconfigured host/root handler.
- Install a `NullHandler` idempotently. Do not remove host-owned handlers or replace handlers wholesale.
- On diagnostic activation, make sure DEBUG records can reach Launch-owned handlers, while preserving/restoring the prior effective logger level when no active diagnostic sessions remain. Logger level is shared process state, so concurrent sessions need a synchronized reference-counted or otherwise carefully scoped policy; one run must not restore a level while another still requires DEBUG.
- File format per plan: `%(asctime)s.%(msecs)03d | %(levelname)-8s | %(name)s | %(message)s`, date format `%Y-%m-%d %H:%M:%S`; UTF-8, append mode, DEBUG level. The log directory is relative to the current working directory and created only when a file-logging run starts.

### Concurrent runs

The feature plan calls for unique run IDs and context variables. A `ContextVar` can correlate normal synchronous execution and asyncio task context, but the current engine itself is synchronous and has mutable `Probe.state`/`history` with no synchronization. Separate processes naturally isolate loggers; separate probes in one process can only be considered supported after test coverage. Concurrent calls to `launch()` on the same `Probe` are not safe based on inspected code.

Attaching multiple per-run handlers to the shared `launch` logger means every record encounters each handler. A run-ID filter is required to prevent cross-file leakage. The active run ID must be set for every log-emitting execution context; context variables do not automatically solve propagation into newly created worker threads. If tools can spawn threads and expect their logs to be attributed, explicitly propagate context (or document that child-thread logs are not correlated in v1). Keep sequence assignment and event append atomic, since log and snapshot emitters may race if threaded tools are ever supported.

Create a concurrency policy before advertising parallel runs: either support only distinct processes and sequential probe runs in v1, or define and test same-process concurrent distinct-probe behavior. Do not infer that a thread-safe event list alone makes Probe instances safe to run concurrently.

### Handler teardown

Store exact handler instances owned by a session. In `finally`, remove only those instances, flush/close file handlers, restore prior context, and preserve handler/logger state owned by the host. Avoid closing or changing pre-existing host handlers. Tests should assert cleanup on text return, normal loop termination, tool error, and API error.

## WebSocket/server decisions and safety

The current requirements do not provide a WebSocket implementation. Choose a maintained dependency compatible with the project's supported Python versions, record it in the dependency manifest actually used for installation, and test its server/thread integration. Avoid implementing RFC 6455 by hand unless there is a reviewed, tested protocol implementation plan. The HTTP endpoint may serve the embedded single-file page; the WebSocket endpoint streams JSON events.

Use `127.0.0.1` and OS-assigned port `0`; obtain the assigned port from the bound socket before announcing readiness. Signal readiness with a `threading.Event`; open the browser only after the server is listening. Browser launch failure must not fail agent execution. Since loopback UI still exposes prompts/state to local processes and potentially sensitive data, document the risk, avoid external interface binding, validate expected paths/origin/host as appropriate to the selected server, and do not expose the server outside the local machine.

Maintain replay history in sequence order under synchronization. A connecting client must receive a consistent replay/live boundary so it neither misses nor duplicates events emitted during replay. Bound memory use or document the intended retention behavior for long runs; the plan's unbounded `events` list could grow substantially for large state snapshots. Any cap must not silently violate the promised replay guarantee. At end, emit `run_finished`, attempt only a bounded flush, and ensure a slow/disconnected browser cannot hold up or fail the agent run.

The dashboard must render log messages and state as text/escaped JSON rather than injecting untrusted content as HTML. Keep it fully self-contained/offline per v1 plan. Filters should only affect rendering, not erase stored events; auto-scroll should stop following when the user scrolls back.

## Phased implementation order

### Phase 0 — Resolve contracts before coding

1. Choose and record supported concurrency scope (sequential only, distinct process, or separate concurrent probes in one process).
2. Choose a WebSocket dependency/server lifecycle and record supported Python versions/dependency metadata. Decide how a daemon thread interacts with that server's API.
3. Finalize snapshot JSON normalization, capture-failure policy, error annotation, and whether `get_input_list()` may be safely reused after addressing its missing-key and print side effects.
4. Decide whether current `print()` statements remain console output or selected core messages are migrated to `launch` logging. Do not promise capture of arbitrary prints.

### Phase 1 — Session/event foundation: `launch/diagnostics/session.py`

Implement run and call identifiers, UTC millisecond timestamps, a synchronized monotonic sequence counter, event factories for log/snapshot/control messages, immediate JSON-safe freezing, thread-safe history/queue, and context-variable management. Verify sequence monotonicity when log and snapshot emission interleave; verify emitted state does not change after source state mutation.

### Phase 2 — Scoped logging: `launch/__init__.py`, `launch/diagnostics/logging_bridge.py`

Install the package `NullHandler` idempotently. Implement opt-in per-run file handler and UI log handler, exact-handler removal, run filtering, level restoration/ref-counting, and the required formatter. `WebSocketLogHandler.emit()` should create/enqueue an event only, catch internal errors with `handleError(record)`, and never perform network writes or raise into application code. Do not add a console handler.

### Phase 3 — Public options and tool integration: `launch/launch.py`, `launch/probe.py`

Forward optional disabled-by-default configuration into each probe. Add run-context setup and `try/finally` teardown around the complete `Probe.launch()` body while preserving its current returns and exception behavior. Add before/after snapshots at `Probe.run_tool()` around the actual callable, not around result truthiness. Ensure call context is reset on every path. Make state acquisition non-breaking for probes lacking `Documents` or `ChainOfThought`.

### Phase 4 — Server/replay/browser launcher: `launch/diagnostics/server.py`

Implement loopback bind on port 0, readiness/port discovery, background serving, static page response, WebSocket endpoint, ordered replay and live event delivery, and bounded end-of-run flush. Test startup failure, browser-open failure, no connected client, disconnected client, slow client, and simultaneous replay/live arrival.

### Phase 5 — Dashboard: `launch/diagnostics/static/index.html`

Build the offline single-document UI with run ID/port/connection lifecycle banner, strict sequence ordering, log badges/logger/message, before/after tool state cards and collapsible JSON, level/type filters, and auto-scroll. Escape all event data.

### Phase 6 — Verification and docs

Implement deterministic tests without network/API access. Update `Documentation/README.md` with opt-in examples and a clear instruction to ignore `logs/` in the host project. Update dependency documentation/manifest only after the server dependency decision.

## Verification matrix

| Test | Setup and assertion |
| --- | --- |
| Default silent mode | Import package and construct `Launch`/`Probe` with defaults in a temporary working directory. Assert no `logs/` creation, no new handlers beyond the package `NullHandler`, no root logger mutation, no socket/thread/browser activity. |
| Existing API compatibility | Construct with `Launch(api_key)` and call `init_probe(protocol)`; assert old call shape remains valid and feature flags default false. |
| Logger scope | Attach test handlers to host root and third-party loggers; emit a launch record. Assert Launch-owned events/files contain only `launch` hierarchy records, no third-party record is captured, and host logging continues. |
| File mode | In a temporary cwd, enable file logging and emit DEBUG through CRITICAL Launch records. Assert expected filename pattern, UTF-8 output/formatter, no snapshot JSON in file, exact handler cleanup, no server/browser. |
| File isolation | If same-process concurrent runs are supported, interleave records under two run IDs and assert each file receives only its own records and level/cleanup state remains correct. Otherwise assert unsupported scope is documented. |
| Snapshot pair | Use a fake registered tool and deterministic fake session/state provider; assert before then after share call ID, have distinct sequence IDs, correct phases/name, and match tool boundary. |
| Tool exceptions | Fake tool raises. Assert after-frame still appears with defined error metadata, original exception reaches existing `Probe.launch()` handling, and context resets. Also test falsey return and `Goal_complete`-like termination. |
| Snapshot immutability/serialization | Mutate state/history after capture; assert prior event remains unchanged. Include SDK/history-like values or reject/normalize them by contract. Assert capture/encoder failure cannot prevent tool invocation. |
| Missing module state | Probe with neither, either, and both `Documents`/`ChainOfThought`; assert snapshot/input path has the defined behavior and no accidental `KeyError`. |
| Session cleanup | Cover normal return on response text, termination, tool exception, API exception, and server/browser startup failure. Assert only owned handlers are removed/closed and original return/exception is preserved. |
| Server startup/replay | Bind two independent servers and assert distinct ephemeral ports; emit events before a client connects and assert complete ordered replay followed by live stream with no duplicates/gaps. |
| Server failure/responsiveness | Test no client, dropped client, slow client, browser failure and bounded flush; assert agent execution is not blocked by network delivery. |
| UI contract/security | Feed mixed log/snapshot/control events; assert strict seq rendering, filters do not discard backing events, lifecycle status transitions, and event content is escaped rather than interpreted as HTML. |
| Test baseline separation | Keep unit tests deterministic and independent from `test.py`, which is interactive and may call the API. |

## Documentation and release acceptance

Before calling v1 implementation complete, verify that the public constructor/API and each wire field match the implementation plan; every new module is referenced accurately in docs; the documented dependency exists in the installation manifest; no default path creates disk/network/browser/thread side effects; all run resources close on every return/error; and the agreed concurrency and snapshot-failure policies are explicit. Document that snapshots can contain prompts, user inputs, and tool-related state, and that `logging_file=True` writes logs beneath the caller's current working directory. Users enabling file logging should add `logs/` to their host project's `.gitignore`.
