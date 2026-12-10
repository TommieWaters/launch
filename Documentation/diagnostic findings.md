# Observability Diagnostics: Current Findings

## Scope and verification status

This report is based on a static inspection of the current repository, including the observability implementation guide, Phase 0 decisions, README, application entry points, `Probe`, the diagnostics session/logging bridge/server, the dashboard page, `requirements.txt`, and the available scripts. No code execution, dependency installation, browser launch, or live API request was possible in this inspection environment. Findings about source wiring are verified from the checked-in code; dependency/runtime/browser behavior is listed as a check rather than asserted as the actual cause.

## High-confidence causes of the reported symptoms

### 1. The supplied `main.py` does not enable the dashboard

`main.py` constructs `Launch(api_key=os.environ["OPENAI_API_KEY"])` with both diagnostics flags left at their defaults (`ui=False`, `logging_file=False`). Under that entry point, `Probe.launch()` takes its diagnostics-disabled path and never creates a session, starts the server, or invokes `webbrowser.open()`.

`test.py` is the only inspected host script that currently opts in: it uses `Launch(..., ui=True)`. `example.py` also uses the defaults. If the user is running `main.py` or `example.py`, the immediate correction is to pass `ui=True` to that script's `Launch` constructor.

```python
launch = Launch(api_key=os.environ["OPENAI_API_KEY"], ui=True)
```

The flag belongs on `Launch`, not on `init_probe()` or `Probe.launch()`, according to the documented public API.

### 2. Console silence is an intentional consequence of the logging migration

The package initializer installs a `logging.NullHandler` on the `launch` logger. It does not install a console handler or configure the root logger. The diagnostics logging bridge attaches only a file handler when `logging_file=True` and a WebSocket event handler when `ui=True`; it deliberately does not attach a console handler.

Consequently, replacing `print()` with `logger.info()` does not preserve terminal output. With both flags false, the package is designed to be quiet unless the host application configures Python logging. With `ui=True`, records are sent to the dashboard, not to the terminal. With `logging_file=True`, records are written to `./logs/launch-<run_id>.log`, not to the terminal.

To see package logs in a host terminal, configure logging in the host script. For example:

```python
import logging

logging.basicConfig(level=logging.INFO)
```

This is host-application configuration; the library itself should continue not to call `basicConfig()` or mutate root logging. The exact desired behavior could also be changed in the library, but that would be a product/API decision because the current specification explicitly excludes an automatic console handler.

### 3. Dashboard startup failures are swallowed and may be invisible

`Probe.launch()` catches exceptions from diagnostics logging setup, importing/starting the dashboard server, and opening the browser. It emits warnings through `logger.warning()` and continues the agent run. This is meant to keep diagnostics from breaking the agent, but there is no guaranteed visible fallback when startup fails:

- the package has no console handler;
- when the server failed, the UI event handler has no working browser/server to display its event;
- file logging is optional and may not be enabled.

Thus a missing dependency, bind/startup error, or browser-launch failure can look exactly like “nothing happened.” For troubleshooting, enable host console logging as above, and inspect the runtime environment and actual warning records. Do not assume a server failure is reported in the terminal by the library.

## Ordered checks to get the dashboard running

1. **Confirm the script actually run opts in.** Verify the executing script uses `Launch(..., ui=True)`; the checked-in `main.py` currently does not.
2. **Install requirements into the same Python environment used to run the script.** The repository declares `websockets>=15.0` in `requirements.txt`; the dashboard server imports the `websockets` package when UI startup occurs. Run `python -m pip install -r requirements.txt` with the interpreter used for the application. A dependency installed in another virtual environment will not satisfy this import.
3. **Enable host-side console logging temporarily.** Configure the root/host logger in the application to reveal the warnings that `Probe.launch()` emits when server or browser startup fails. This does not require changing library logging behavior.
4. **Check whether a graphical browser is available.** The server uses `webbrowser.open()` on `http://127.0.0.1:<ephemeral-port>`. In headless sessions, containers, remote shells, or systems without a registered browser, this may return false or raise; the code catches that and continues. Open the URL manually only if the server is still alive during the run.
5. **Distinguish start timing from API execution.** The UI startup is attempted synchronously near the beginning of `Probe.launch()`, before the Responses API loop. If no browser appears, first inspect opt-in, dependency, and startup/browser warnings rather than waiting for the model/tool flow.
6. **Use `logging_file=True` only as an additional diagnostic channel.** It creates `./logs/` relative to the process working directory and captures `launch`-hierarchy log records. It does not capture snapshots or stdout/stderr. Add `logs/` to the host project's `.gitignore` if enabled.

## Follow-up changes for the actual reproduction path

The source confirms that `test.py` enables `ui=True`, but before this follow-up it did not configure a host console handler. It now calls `logging.basicConfig(level=logging.INFO, ...)` as an explicit setting in this interactive reproduction script. This is intentionally host-side configuration: the reusable library still does not configure root logging or add a console handler by default.

`Probe.launch()` now logs the dashboard URL after the server reports readiness and before calling `webbrowser.open()`. In the reproduction script, that INFO record and startup warnings should be visible in the terminal. This makes the likely failure modes distinguishable: a server/dependency exception should report its error; a false browser-launch result should report a warning and the URL should be available for manual opening while the run is active. The URL is not proof that the browser or server works, and runtime verification is still required.

### Dashboard finished-banner regression (fixed in this follow-up)

In `launch/diagnostics/static/index.html`, the WebSocket `close` event previously overwrote the “Run … finished” status immediately after a `run_finished` event. The close handler now preserves the finished status once that event has been received.

### The dashboard is available only during the active run

The server is created inside `Probe.launch()` and shut down in its `finally` cleanup. The page/event history is in memory for the run, not persisted for later access. This matches the current design, but a browser opened after the process/run ends cannot retrieve the old dashboard stream.

### Existing `test.py` is not an automated regression suite

The repository has no assertion-based test directory or CI test configuration in the inspected tree. `test.py` is an interactive task/API script (it can make API requests and use `input()` via the Chat module), not a deterministic test of logger routing, server startup, browser launch, or WebSocket replay. The Phase 0 decision document explicitly defers adding a formal automated test suite for v1. That leaves the specific failure modes above without an in-repository reproducible regression check.

### The diagnostics error path needs an observable fallback

The current best-effort policy (catch startup failures and continue) is reasonable, but it should report failures through a channel visible even when the diagnostics UI itself cannot start. Options include a documented host logging recipe, a configurable fallback console handler, or returning/recording a startup status to the caller. A library-owned console handler would change the stated no-console design and should be chosen deliberately, not added as an accidental side effect.

## Practical reproduction checklist

Run the application from the intended virtual environment, with temporary host-side logging enabled and an explicit UI flag:

```python
import logging
import os
from launch import Launch

logging.basicConfig(level=logging.INFO)
launch = Launch(api_key=os.environ["OPENAI_API_KEY"], ui=True)
probe = launch.init_probe(protocol={"role": "diagnostic smoke test"})
# Add the required modules and invoke probe.launch() as in the host application.
```

Before running, confirm the selected interpreter can import `websockets` and that the environment has a browser/desktop session. If the server starts but the browser does not, use the logged server URL/port while the run is active or inspect the browser registration. The current server binds only to loopback (`127.0.0.1`) and an OS-assigned port, as intended.

## Summary

The checked-in code already explains both primary symptoms without requiring a deeper runtime bug: the checked-in `main.py` does not set `ui=True`, and the print-to-logging migration intentionally removed terminal output without adding a console handler. If UI is enabled in the actual running script and no browser still opens, startup errors are caught and not guaranteed to reach the console; check the `websockets` installation in the active environment, host-side logging, and browser availability. Runtime reproduction remains necessary to identify which of those environment-dependent conditions applies.