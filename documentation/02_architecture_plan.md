# Command Execution Module — Architecture Plan

**Repository target:** `documentation/02_architecture_plan.md` (workspace location: `launch0.02/documentation/02_architecture_plan.md`)  
**Audience:** implementation and QA engineers  
**Status:** implementation blueprint; no source code has been changed by the architect.

## 1. Design summary and verified baseline

Implement an opt-in `CommandLineModule` that contributes one `run_command` function tool and one shared state key. The module is deliberately separate from `Launch` and `Probe`: hosts opt in with the existing `probe.add_modules([CommandLineModule(...)])` pattern. Use Python standard-library facilities only (`pathlib`, `os`, `shlex` or a narrowly defined platform tokenizer, `subprocess`, `threading`, `signal`, `math`, and `logging`); add no runtime dependency.

Verified repository conventions:

- `launch/modules/module.py`: `Module.apply_to(agent)` takes state keys from the instance's `state`, identifies callable methods defined on the concrete class, binds them directly to the probe, and copies the module's tool schema and prompt. It rejects state/method/schema collisions before mutation. Tool methods receive the decoded argument dictionary. Crucially, it does **not** transfer arbitrary constructor attributes; a handler bound to the probe sees the probe as `self`, not the originating module. It also binds every callable in the concrete class dictionary except dunder methods and `apply_to`, including underscore-prefixed helpers. The command module must explicitly bridge host configuration at attachment and keep implementation helpers at module scope.
- `launch/modules/file_system.py`: the constructor resolves its configured root; its path helper creates a missing root and checks resolved paths against the root. The default is `./workspace` from host-process cwd. However, the `Module.apply_to` binding behavior above means an instance-only custom `root_dir` is not copied to the probe, so do not infer from the constructor alone that custom FileSystem configuration survives attachment. This command module must implement and test its own configuration handoff; do not modify FileSystem as part of this feature.
- `launch/probe.py`: `Probe.add_modules` applies modules explicitly, `run_tool` dispatches registered function names, and every non-terminating tool must return a truthy value. Probe state is serialized into model input. Optional diagnostics snapshot that input, so command history and results are sensitive.
- `launch/modules/__init__.py` is the public module export list. `launch/launch.py`/`Probe` constructors need no change.
- `requirements.txt` has no pytest entry; existing tests use pytest, but there is no package/build/CI manifest. `test.py` is an interactive, API-backed task script and is not a test suite.

The module is a privileged host capability, **not** a sandbox. Static command and path screening cannot constrain arbitrary code in an allowed executable or script. The host must use an ordinary least-privilege account and an external OS/container sandbox where hard containment is required.

## 2. File change manifest

| Action | Exact repository path | Responsibility |
|---|---|---|
| Create | `launch/modules/command_line.py` | `CommandLineModule`, schema/prompt, configuration validation, conservative single-command parsing and screening, workspace/path checks, bounded subprocess lifecycle/output, paired history, privacy-safe diagnostics. |
| Modify | `launch/modules/__init__.py` | Import and include `CommandLineModule` in `__all__`, matching the existing public imports. Do not auto-attach it. |
| Create | `tests/test_command_line.py` | Offline unit/integration tests for schema/attachment, command outcomes, security denials, resource bounds, history and environment. Inject process creation where possible; use short-lived local child processes only. |
| Modify (recommended) | `documentation/README.md` | Add the module to the module interface guide, explicit opt-in usage, constructor defaults, security-boundary warning, privacy note, and test invocation. Do not imply that workspace validation is a sandbox. |
| Do not modify | `launch/probe.py`, `launch/launch.py`, `launch/modules/file_system.py`, `requirements.txt`, `test.py` | Existing lifecycle/API remains unchanged; reuse conventions without changing unrelated module behavior. No new runtime package is necessary. |

`documentation/02_architecture_plan.md` is this deliverable and is the only documentation file being authored in this architecture task. The README update above is downstream implementation documentation, not a prerequisite for the runtime interface.

## 3. Public interface and schemas

### 3.1 Module construction

Provide this public interface (exact spelling; annotations may be added consistently with the repository):

```python
class CommandLineModule(Module):
    def __init__(
        self,
        workspace_root: str | os.PathLike[str] | None = None,
        *,
        timeout: float = 30.0,
        popen_factory: Callable[..., subprocess.Popen] | None = None,
    ) -> None: ...

    def apply_to(self, agent) -> None: ...

    def run_command(self, tool_args: dict[str, Any] | None = None) -> str: ...
```

`Module.apply_to` binds `run_command` to the probe, so reading `self.workspace_root`, `self.timeout`, or `self.popen_factory` in the bound handler would incorrectly read attributes from the probe. Preserve these constructor settings with a narrowly scoped `CommandLineModule.apply_to` override: first preflight that the reserved private probe-attribute names `_command_line_workspace_root`, `_command_line_timeout`, and `_command_line_popen_factory` are absent; then call `super().apply_to(agent)`; only after the base attachment succeeds, copy the three validated settings onto those private probe attributes. The base method has already completed its own state/method/schema collision checks before mutation, and the preflight prevents a private-attribute collision from causing partial attachment. The new attrs are not included in `agent.state` and therefore are not serialized into model input. A second attachment is rejected before mutation (also by the existing schema/state collision rules). `apply_to` itself is excluded by `Module.apply_to`'s method-copy logic. Keep every other helper as a module-level function: any extra callable declared on `CommandLineModule`, even `_private`, would also be bound onto the probe and enlarge its method/collision surface. `run_command` reads its configuration from the private attributes installed on the probe. Tests must attach to a real `Probe`-shaped object and verify custom root, timeout, factory, and collision atomicity.

- `workspace_root=None` selects `./workspace`, resolved from `Path.cwd()` in the same way as `FileSystem`; a supplied root is resolved and created as needed before launch. Root establishment failure is converted to a paired execution-error result. Keep the public parameter name `workspace_root` distinct from FileSystem's `root_dir` to describe this capability clearly.
- Validate `timeout` in the constructor: require a finite positive real number, reject booleans/non-numbers, and cap at 60 seconds. Default is exactly 30 seconds. Invalid configuration raises `ValueError` before any invocation. Keep the validated value immutable for the instance. A `timeout` override per call is not part of the tool API.
- `popen_factory` is an optional test seam, defaulting to `subprocess.Popen`; tests can inject a recorder/failing stub without starting processes. Do not expose arbitrary environment configuration or shell options as public tool fields.
- Initialize per-instance `self.state = {"command_history": []}`. Confirm this key against the current module set during implementation; the existing module state keys are `objectives`, `working_memory`, and `chain_of_thoughts`, so no current collision is present. The module class owns a single function schema and a concise prompt describing tool use and the non-sandbox limitation.

### 3.2 Tool contract

Register exactly this one function schema:

- `type: "function"`, `name: "run_command"`.
- Required object property `command` of JSON-schema type `string`.
- `required: ["command"]`; `additionalProperties: false`.
- Description: one executable and its ordinary arguments, no shell syntax, fixed workspace cwd, runtime/output bounds, and a warning that the tool is screened rather than sandboxed.

The bound handler follows the repository's `tool_args` convention. Although the external schema requires a string, the handler must defend against missing, malformed, empty, whitespace-only, and non-string runtime values because the dispatch boundary should not rely solely on model/schema validation.

## 4. Internal boundaries, parsing, and security policy

Keep helpers private to `command_line.py` unless implementation proves a separately testable module is necessary. Implement helpers as module-level functions, not additional `CommandLineModule` methods, because `Module.apply_to` binds every callable concrete-class member to the probe. Suggested private seams: `_parse_command(command) -> list[str]`, `_validate_command(tokens) -> None`, `_validate_paths(tokens) -> None`, `_build_environment() -> dict[str, str]`, `_execute(tokens, config) -> formatted outcome`, and `_record_attempt(state, command_marker, result) -> None`. Helpers should raise a private/ordinary `ValueError` for policy rejection and never log submitted text, tokens, paths, output, environment, or history.

### 4.1 Parse exactly one argv; never a shell

1. Reject non-string command input before parsing. Reject empty/whitespace-only input without process creation.
2. Before tokenization, scan conservatively for shell/control syntax and malformed input. Reject command strings containing control operators, substitution/expansion, redirection, backgrounding, or line breaks, including `;`, `&&`, `||`, `|`, `<`, `>`, backticks, `$(`, `$`, `%` expansion forms, and unescaped shell-control `&`. Reject NUL and malformed/unbalanced quoting. False-positive rejection of an argument containing a metacharacter is preferable to interpreting it differently.
3. Tokenize into argv without invoking a shell. On POSIX use a strict `shlex` tokenizer with shell execution disabled by construction (the tokenizer only splits; it does not execute or expand). For Windows, do not feed the input to `cmd.exe` or PowerShell; implement/test a deterministic argv tokenizer compatible with ordinary quoted executable/argument forms, or explicitly fail closed on syntax that cannot be parsed consistently. Do not silently accept shell-specific constructs. Document supported-platform behavior.
4. Reject empty argv and commands whose executable basename (case-insensitive where applicable) is a command interpreter or wrapper, including `sh`, `bash`, `zsh`, `dash`, `fish`, `powershell`, `pwsh`, `cmd`, and common aliases/wrappers such as `env`, `nohup`, `setsid`, and `start`. Also reject interpreter/wrapper forms when the basename has an executable suffix (for example `.exe` on Windows). Keep a documented denylist extensible only through code review, not tool-provided configuration.
5. Reject `cd`, `pushd`, and `popd`; they are not valid standalone commands and cwd is fixed. Reject recognizable command-background forms (`&`, `nohup`, daemon flags/forms) before process launch.
6. Never set `shell=True`; use `Popen(argv, shell=False, ...)` with the parsed argument list. Do not evaluate startup files, environment expansion, globs, command substitution, pipelines, redirects, or chaining. A command that requires shell behavior is unsupported.

The parser is a conservative syntax filter, not a semantic proof of what an arbitrary executable will do. A permitted program may itself launch code, network operations, or other processes; do not claim otherwise.

### 4.2 Path-boundary screening

Use the resolved, canonical workspace root as the boundary. Create it if missing, then resolve it again before checking/launching. For every recognized path token, resolve existing components (including symlinks) using `Path.resolve(strict=False)` or an equivalent safe canonicalization; reject if the result is not `is_relative_to(root)`. This catches a present workspace symlink pointing outside and traversal such as `../outside`. Treat the workspace root itself as inside.

Because arbitrary executables have different argument grammars, make the detectable-path policy explicit and testable rather than claiming to identify every path:

- Always inspect executable token when it is absolute or path-like; inspect all absolute paths, POSIX roots, drive-letter paths, UNC/device forms, and path-like relative tokens (`.`, `..`, path separators, `~`, or option values containing such forms). Recognize Windows absolute forms with `PureWindowsPath`/platform-aware checks even when running on POSIX; reject an outside platform-specific absolute form rather than treating it as an ordinary filename.
- Inspect tokens following recognized path-valued options (e.g. `--path`, `--file`, `--config`, `--output`, `--directory`, `--root`, `--target`, and common short forms such as `-o`, `-I`, `-L`) and assignments whose key denotes a path/file/dir/root/output/input/config. Inspect `--key=/path`, `-o/path`, and equivalent combined tokens.
- Resolve relative path-like tokens against the fixed workspace root; do not use the process cwd implicitly. Reject any candidate resolving outside. Fail closed on a path that cannot be normalized unambiguously.
- A bare executable name found using the sanitized `PATH` is a program name, not an explicit path token. It may resolve outside the workspace; this is necessary to run ordinary test/build tools and does not grant filesystem confinement. Explicit absolute/relative executable paths outside the workspace are rejected. Tests requiring an external interpreter can inject `popen_factory` or invoke an allowed bare name through a controlled test PATH where applicable.

Document limitations: static detection cannot know all positional path operands or paths constructed internally by a program. No path check makes allowed code safe from host-level access.

### 4.3 Denylist and invocation-wide checks

Apply case-folded checks to executable and all arguments, not just argv[0], so nested recognizable invocations cannot bypass policy. Reject:

- Destructive commands: `rm`, `rmdir`, `unlink`, `shred`, `wipe`, `del`, `rd`, `erase`, `mkfs`, `dd`; `find` with `-delete`; `xargs` invoking `rm`; and `git clean` with destructive flags. Reject destructive variants regardless of target/flag ordering.
- Privilege and identity/permission changes: `sudo`, `su`, `doas`, `pkexec`, `runas`, `chown`, `chmod` (all chmod modes, including permissive and setuid/setgid forms), and user/group management tools (e.g. `useradd`, `usermod`, `userdel`, `groupadd`, `groupmod`, `groupdel`, `passwd`, platform equivalents). Do not retry or elevate denied commands.
- Direct network, download, listener, exfiltration, and common reverse-shell utilities/patterns: `curl`, `wget`, `nc`, `ncat`, `netcat`, `socat`, `telnet`, `ftp`, `ssh`, `scp`, `sftp`, `tftp`, `irm`/`iwr`, common PowerShell download/encoded execution forms, and recognized listener/reverse-shell forms. Reject common download-to-shell and background/daemon launch forms.
- `git clean` destructive option combinations (including short/long force/directory flags); do not block harmless `git status` solely because it is git.

Token matching must avoid relying only on a raw substring (`rm` inside `format` is not a command). Normalize path/basename and option spelling; inspect each token for command-position patterns, nested invocations (`xargs rm`, interpreter/module forms as relevant), and dangerous option combinations. Error messages state policy category and rejection, never echo raw tokens. Maintain an explicit allow/deny test table.

The denylist is not complete mediation. Arbitrary permitted executables (including test runners and project scripts) can still perform destructive, network, or privilege-related behavior within the ordinary host identity; external sandboxing and least privilege remain the security boundary.

## 5. Process, environment, output, and result contracts

### 5.1 Minimal child environment

Build a new environment dictionary; never copy `os.environ`. Document and pass only the minimum required variables, initially a controlled `PATH` derived from `os.defpath` (plus only specifically approved platform runtime locations if required), a safe locale (`LANG`/`LC_ALL` where supported), and on Windows only essential system variables such as `SystemRoot`/`WINDIR` if process creation requires them. Never inherit secrets or loader/injection variables (`LD_PRELOAD`, `LD_LIBRARY_PATH`, `DYLD_*`, `PYTHONPATH`, `PYTHONHOME`, credential/API keys, etc.). Do not record environment values. If a future option allows a host-supplied search path, validate that it is an explicit host configuration, document the one allowed variable and handling, and never expose it as a model tool argument. Do not silently inherit an unsafe host PATH.

### 5.2 Spawn and interactive input

Use `Popen` with `cwd=resolved_workspace_root`, `stdin=subprocess.DEVNULL`, `stdout=PIPE`, `stderr=PIPE`, `shell=False`, and a clean environment. The agent receives no PTY and no inherited terminal input. Use `close_fds=True` where supported. Start a process group/session (`start_new_session=True` on POSIX; a new process group creation flag on Windows where available) to support cleanup.

Catch process-start, root creation, path resolution, decoding, and cleanup errors at a user-facing boundary. Never return a raw traceback. For any process that started, include its exact return code unless it timed out; for timeout say so explicitly. Clearly distinguish `stdout` and `stderr`, including explicit empty labels where useful. For nonzero exit, preserve the exact status and stderr. Every returned result must be non-empty and truthy.

### 5.3 Bounded output capture

Do not use an unbounded `communicate()` result. Drain stdout and stderr concurrently with reader threads (or an equivalent bounded nonblocking mechanism), each reading fixed-size byte chunks, retaining only a bounded prefix and continuing to drain/discard excess so a full pipe cannot deadlock the child. Keep per-stream buffers capped at 20,000 bytes (or less); decode UTF-8 with replacement. Render captured stdout then stderr in a fixed order and enforce a **combined maximum of 20,000 characters** across included stdout and stderr. If combined captured text exceeds the budget, retain the deterministic prefix (stdout first, then available stderr) and append a short, documented truncation notice outside the output budget. Status metadata and that notice are outside the 20,000-character combined captured-output limit, as specified. Mark truncation if either stream has discarded data. This gives bounded memory independent of child output and deterministic formatting; test exact boundary and multibyte decoding.

If implementation uses per-stream byte caps, ensure final composition cannot exceed the combined character ceiling; retain enough discarded-byte indicators to report truncation. Reader threads must be daemonized or otherwise bounded on cleanup, because a detached descendant can retain pipe handles; direct-child and process-group cleanup is mandatory where supported, but no guarantee is made for detached descendants.

### 5.4 Timeout and cleanup

Default 30 seconds; constructor accepts finite values `0 < timeout <= 60`. Wait only for the configured bound. On timeout, terminate the process group/session where supported, then force-kill after a short bounded grace period; on Windows use best available process-group/direct-child termination and document platform limitations. Always ensure the direct child is no longer running before returning. Collect output available after termination within a bounded drain/join interval. Result reports timeout, bounded output, and cleanup outcome if cleanup cannot be confirmed; history still gets a complete pair. Never return apparent success while an intentionally backgrounded command is running. Detached descendants are outside the guarantee.

### 5.5 Result formatting and history invariants

Format a stable human-readable result including an outcome category (`completed`, `rejected`, `invalid input`, `timed out`, or `process start/execution error`), exit code where started and not timed out, and separately labelled stdout/stderr when available. No traceback; a concise exception category/message may be rendered if safe, but exception detail must not leak secrets or raw environment. Return exactly this final result and store that same string in history (there is no redaction difference).

Use a deterministic invalid-input marker when no submitted string can safely be stored: `<invalid command: missing>`, `<invalid command: arguments type=<type>>`, or `<invalid command: non-string type=<type>>`; include only the condition/type, never stringify the supplied value. When command is any string—including empty and whitespace-only—store the exact original string unchanged.

For every call, build the result first, then append `[recorded_command, result]` as one logical operation to `self.state["command_history"]`; trim oldest whole pairs so at most 100 pairs / 200 list entries remain. Do not append a command before result construction, and do not log args or result. Ensure the append/trim code is centralized and runs for success, nonzero status, validation rejection, invalid input, timeout, startup failure, and root/execution errors. Since module tool handlers return a truthy string for all these cases, Probe dispatch will produce normal tool outputs.

## 6. Logging and privacy

Use `logging.getLogger(__name__)`, consistent with existing modules. Log only operation/outcome, error type/category, duration, exit status, output character count/truncation flag, and history pair count. Never log command text, argv, stdout, stderr, environment, workspace path, or state contents. Do not use exception messages in logs. Remember that `Probe.get_input_list()` and optional diagnostics snapshots include shared state and command results; operator documentation must treat both as sensitive. Do not change diagnostics behavior or claim its snapshots are sanitized.

## 7. Error and edge-case table

| Condition | Spawn? | User result | History |
|---|---:|---|---|
| Missing args/command or non-string value | No | Truthy invalid-input result; marker identifies only missing/type | One marker/result pair |
| Empty or whitespace-only string | No | Truthy validation rejection | Exact original string/result pair |
| Malformed quoting, NUL, shell syntax/wrapper, `cd` family | No | Clear rejected-policy category without echoing input | Exact string/result pair |
| Destructive, privilege, network/listener, daemon/background form | No | Clear category-specific rejection | Exact string/result pair |
| Detectable outside path or outside-pointing symlink | No | Workspace path rejection | Exact string/result pair |
| Root creation/resolution fails | No | Execution setup failure, no traceback | Exact string/result pair |
| Executable cannot start | Attempted spawn fails | Process-start failure, no raw traceback | Exact string/result pair |
| Child returns zero/nonzero | Yes | Exit status plus bounded, labelled stdout/stderr | Exact string/result pair |
| Timeout | Yes | Timeout status, bounded available output, cleanup outcome | Exact string/result pair |
| Output exceeds budget | Yes | Deterministic prefix and truncation notice; combined included output <=20,000 chars | Same bounded result stored |
| Detached descendant evades process group | Yes | Direct child cleanup attempted; report only bounded outcome | Pair retained; explicitly outside containment guarantee |

All tool outcomes, including denials, are ordinary truthy result strings; no exception is required for expected user errors. Unexpected implementation exceptions must be caught at the handler boundary, categorized without traceback, and paired so Probe does not lose the invocation result. Constructor configuration errors are the exception: reject invalid timeout immediately before calls exist.

## 8. Requirement traceability matrix

| Requirement | Concrete design mapping |
|---|---|
| REQ-01 Explicit module integration | Create `launch/modules/command_line.py`; export in `launch/modules/__init__.py`; `Module.apply_to` and `Probe.add_modules` unchanged; explicit opt-in only. Test no implicit registration and one schema/handler. |
| REQ-02 Tool input | One `run_command` function schema, required string `command`, `additionalProperties: false`; handler validates malformed runtime inputs without spawning. |
| REQ-03 Single-command execution | Strict conservative tokenizer and metacharacter/malformed syntax rejection; no shell; block shell wrappers and `cd`/`pushd`/`popd`; argv to `Popen(shell=False)`. |
| REQ-04 Working directory | Resolve and create configured root (default `./workspace`); every process gets root as cwd; root errors become paired result. |
| REQ-05 Detectable path confinement | Classify path-looking executable/arguments, path-valued flags and assignments; detect POSIX/Windows absolute forms; resolve traversal and existing symlinks; reject outside. Explicit limitation on unknown program grammar and internal paths. |
| REQ-06 Destructive-operation denials | Invocation-wide case-aware command/option deny policy for deletion, `find -delete`, `xargs rm`, destructive `git clean`, `mkfs`, `dd`; reject before spawn. |
| REQ-07 Privilege-escalation denials | Deny `sudo`/`su`/`doas`/`pkexec`/`runas`, ownership/permission and user/group mutation tools including all `chmod`; never retry elevated. |
| REQ-08 Risky network and daemon commands | Deny direct network/download/listener/reverse-shell patterns and background/daemon forms; document permitted-program limitations. |
| REQ-09 Failure result contract | Central result formatter for success/nonzero/reject/start failure/timeout; clear status and labelled output, truthy result, no raw traceback. |
| REQ-10 Attempt/result history | Per-instance flat `command_history`, exact string or safe condition/type marker, one command/result pair for every call, pair-safe 100-pair trim, stored result identical to return. |
| REQ-11 No interactive input | `stdin=DEVNULL`, no PTY/terminal inheritance; bounded timeout and normal failure result for interactive-dependent tools. |
| REQ-12 Timeout | Constructor default 30 sec, finite positive and max 60; process-group cleanup plus bounded grace/force kill; append timeout pair. |
| REQ-13 Output bound | Concurrent fixed-chunk drain with bounded per-stream buffers, combined output capped at 20,000 chars, deterministic prefix and short truncation notice; result/history same bound. |
| REQ-14 Environment hygiene | New minimal documented environment, no `os.environ` copy, no secrets/loader injection variables, no env in history/logs; optional runtime vars only if explicitly allowlisted in docs. |
| REQ-15 No background completion | Reject background syntax/launcher forms; timeout cleanup of child process group and direct child; explicitly exclude detached descendants that evade cleanup. |

## 9. QA plan and acceptance coverage

Create `tests/test_command_line.py` in the existing pytest style. Tests must be offline, must not instantiate `Launch` (which requires API credentials), must not call OpenAI, must not make real network calls, and must not run `test.py`. Use a temporary root and an injected `popen_factory` to assert arguments and emulate process-start failure; for process lifecycle/output tests use short-lived local processes under platform guards or controlled child stubs. Tests of registration can use a minimal fake agent with `state`, `tool_schema`, and `system_prompt`, and/or `Probe.__new__` as existing tests do.

Required test groups:

1. Public export and opt-in registration: import `CommandLineModule` from `launch.modules`; assert exactly one `run_command` schema/handler, required input and no extras; attachment with existing modules remains collision-safe; no command tool exists unless attached.
2. Valid command process contract: assert `shell=False`, `cwd` is resolved temporary root, stdin is `DEVNULL`, environment excludes sentinel host secrets/loader variables, stdout/stderr are distinguished, zero and exact nonzero exit statuses are returned, and state has one matching pair.
3. Invalid input: omitted command, non-dict args, `None`, other non-string type, empty, and whitespace-only; assert no process factory invocation, safe markers/exact submitted strings, truthy result, and complete pair. Non-string sentinel object's repr must never appear in history/result/log.
4. Parser denials: table-driven `;`, `&&`, `||`, pipe, redirection, backticks, `$()`, variable expansion, newline, malformed quotes, backgrounding, each interpreter/wrapper, `cd`/`pushd`/`popd`; assert zero spawn and rejection result.
5. Path controls: outside absolute path, relative traversal, path-valued option and assignment, executable path, POSIX path, Windows drive/UNC/root forms; outside-pointing symlink rejected and inside-pointing symlink accepted where symlink creation is supported. Include missing leaf beneath an outside-pointing existing symlink.
6. Denylist: each deletion/wipe tool; `find ... -delete`; `xargs rm`; destructive `git clean` flag orderings; `mkfs`, `dd`; privilege/identity/permission tools and `chmod` variants; direct downloader/network/listener and recognized daemon/reverse-shell patterns. Assert no process launch.
7. Process outcomes: nonexistent executable/start exception returns no traceback and a pair; timeout kills the direct child/process group where supported, returns within timeout plus bounded cleanup, captures bounded partial output, and records timeout. Interactive programs receive `DEVNULL` and cannot hang beyond timeout.
8. Output/memory and history: output larger than limit (including both streams and multibyte output) is deterministically truncated and combined included payload <=20,000 chars plus notice/status; feed >100 mixed outcomes and assert flat list length <=200, even alignment, exact latest 100 pairs, and no partial pair.
9. Privacy: caplog asserts submitted command, argument, stdout/stderr, environment sentinel, and workspace path never occur in Python log messages; inspect sanitized child environment and verify state intentionally retains command/output as documented.
10. Configuration: default timeout 30, accepted boundary values, reject zero/negative/NaN/infinity/bool/non-number and values >60 before spawn. Test no repository-level API or network interaction.

Acceptance criteria 1–16 are satisfied by the above groups: criteria 1–4 by registration, valid command and input tests; 5–10 by parser/path/denylist tests; 11–13 by startup/timeout/output tests; 14–15 by history/environment/privacy tests; 16 by offline compatibility and integration tests. Keep platform-specific process-group assertions guarded and document unsupported cleanup rather than skipping input/path policy tests silently.

## 10. Ordered implementation/build steps

1. **Freeze touchpoints:** confirm current `launch/modules/__init__.py` exports and state-key set; preserve `Module.apply_to`, `Probe`, `Launch`, FileSystem and diagnostics behavior.
2. **Add module skeleton/schema/config bridge:** create `launch/modules/command_line.py`, subclass `Module`, create independent state and constructor/config checks, define exactly one schema and tool prompt. Implement `apply_to` override with reserved-attribute collision preflight, call the base attachment, then transfer root/timeout/factory to private Probe attributes. Verify method name and schema name both `run_command` so `Module.apply_to` binds correctly; keep all helper functions at module scope so only `run_command` is installed as a callable.
3. **Implement attempt/result invariant first:** normalize safe history marker, centralize paired append and 100-pair trimming, implement truthy formatter and privacy-safe logging categories. Unit-test all invalid-input shapes before any process path is added.
4. **Implement parser and policy:** shell syntax/tokenization, wrapper and fixed-cwd command denials, destructive/privilege/network checks, then explicit path classification/canonicalization. Ensure every rejection is pre-spawn and emits a specific safe reason.
5. **Implement process boundary:** minimal environment, resolved cwd, `stdin=DEVNULL`, `shell=False`, process-group creation, injected factory, process-start errors and bounded timeout cleanup.
6. **Implement bounded pipe draining and output rendering:** reader threads or equivalent bounded drains, deterministic output ordering, 20,000-character combined budget, truncation marker and stable status rendering.
7. **Export and document:** add `CommandLineModule` to `launch/modules/__init__.py`; update README with opt-in example, constructor limits, privacy and non-sandbox warning. Do not add it to `main.py`, `example.py`, `test.py`, or any automatic installation list.
8. **Add and run isolated tests:** add `tests/test_command_line.py`, run only that file and the repository's automated pytest files as available; never run `test.py`. Confirm no credentials/network needed and no unexpected filesystem mutation outside temp fixtures.
9. **Review against REQ-ID matrix:** trace each requirement/acceptance criterion to code and test; check exact output/history limits, no secret logging, process cleanup, path platform behavior, and documentation limitations before merge.
