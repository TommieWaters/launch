# Phase 0 Resolution & Architectural Decisions: Launch Observability (v1)

**Status:** Approved & Locked  
**Target Implementation:** `launch0.01/` (Phases 1–5)  
**Target Python Version:** Python 3.15  

This document resolves all open questions from Phase 0 of the *Observability Implementation Guide*. Do not pause for additional architectural clarification—proceed directly with implementation according to the contracts below.

---

## 1. Concurrency & Execution Scope
* **Execution Model:** `Launch` is strictly **single-threaded and sequential**. While one `Launch` instance can initialize multiple `Probe` instances, probes execute sequentially (one after another), never concurrently.
* **Process Isolation:** Concurrent usage occurs only across **separate Python processes** (e.g., running multiple user scripts simultaneously), which are isolated via OS-assigned ephemeral ports (`127.0.0.1:0`) and unique per-run log filenames.
* **Child Thread Correlation:** Propagate the active `run_id` / `call_id` context to any child threads if spawned, using `contextvars` (via `contextvars.copy_context()` where applicable). Keep event sequence allocation and queue appends thread-safe via a standard `threading.Lock`.

## 2. Public API & Session Lifecycle
* **Canonical Configuration Entry Point:** Add optional `ui: bool = False` and `logging_file: bool = False` parameters to `Launch.__init__(self, api_key, ui=False, logging_file=False)` and forward them into each `Probe` created via `Launch.init_probe(protocol)`. Preserve backward compatibility for existing `Launch(api_key)` and `init_probe(protocol)` calls.
* **Per-Run Session Creation:** Instantiate a fresh `DiagnosticSession` with a unique `run_id` on every invocation of `Probe.launch()` (only when `ui=True` or `logging_file=True`).
* **Guaranteed Cleanup:** Wrap `Probe.launch()` in a `try ... finally` block so that on any exit (normal text response, `terminate()`, tool error, or API error), the session emits `run_finished`, executes a bounded UI flush (up to 300ms), removes and closes its exact `FileHandler` / `WebSocketLogHandler` instances, and restores logger state.

## 3. WebSocket Dependency & Server Lifecycle
* **Dependency & Manifest:** Add `websockets` (latest Python 3.15-compatible release) to `requirements.txt`. Do not hand-roll RFC 6455 WebSocket framing.
* **Server Architecture:** Implement `launch/diagnostics/server.py` using `websockets` (running its event loop inside a background `threading.Thread(..., daemon=True)`), or a lightweight local HTTP + WebSocket setup where `GET /` serves `launch/diagnostics/static/index.html` and the WebSocket endpoint streams JSON events.
* **Port & Browser Startup:** Bind to `127.0.0.1` on ephemeral port `0`, read the OS-assigned port once bound, signal readiness with a `threading.Event`, and open `http://127.0.0.1:<assigned_port>` via `webbrowser.open()`. Browser launch failures must log a warning and never crash the agent run.
* **Replay Buffer:** Keep the in-memory `events` list **unbounded** for v1 so full replay-on-connect is guaranteed without truncation complexity.

## 4. State Snapshots (`before_tool` / `after_tool`)
* **State Source:** Snapshots MUST call `Probe.get_input_list()`. Because `WorkingMemory` (`Documents`) and `ChainOfThought` are standard in active probes, use `get_input_list()` directly (ensuring its existing print output is migrated to `"launch"` logger calls per Section 5, and safely guarding against missing keys with `.get()` if encountered).
* **Hook Placement & Freezing:** Emit `before_tool` immediately before invoking the registered tool callable in `Probe.run_tool(...)` and `after_tool` immediately after in a `try ... finally` block (even if the tool returns a falsy value, calls `terminate()`, or raises an exception). Freeze/serialize the returned list immediately at capture time (`json.dumps(..., default=str)`) so subsequent state mutations do not alter earlier frames.
* **Error Handling:**
  * If a tool raises an exception, include a concise error message indicator on the `after_tool` snapshot (without raw traceback objects or sensitive arguments/results) and re-raise the original exception to preserve existing `Probe.launch()` error handling.
  * If snapshot capture or JSON serialization fails, emit a bounded `snapshot_error` indicator event and allow tool execution to continue uninterrupted.

## 5. Logging Migration (`print()` -> `"launch"` Logger)
* **Full Migration of Core Prints:** Convert existing `print()` diagnostic/progress/error statements across `launch/launch.py`, `launch/probe.py`, and `launch/modules/` into standard Python `logging` calls on module-level loggers (`logger = logging.getLogger(__name__)`, resolving under `"launch.*"`).
* **Default Silence Preserved:** Because `logging.getLogger("launch")` has a `NullHandler` attached by default (and no console handler is added by `Launch`), migrating `print()` calls to `"launch.*"` loggers guarantees that default runs (`ui=False, logging_file=False`) stay completely silent unless the host application configures logging or enables `ui=True` / `logging_file=True`.

## 6. Verification & Documentation Scope
* **Testing:** Skip creating a formal automated unit test suite (`tests/`) for v1. Verify functionality manually via sample script execution (`main.py` / `example.py`) across all four flag combinations (`ui` x `logging_file`) and concurrent script runs.
* **Documentation:** Update `Documentation/README.md` with clear usage examples for `ui=True` and `logging_file=True`, noting that log files are written to `./logs/` in the caller's working directory and recommending that users add `logs/` to their `.gitignore`.
