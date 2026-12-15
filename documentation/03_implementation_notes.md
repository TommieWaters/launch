# Command Execution Module — Implementation Notes

## Summary

Implemented an opt-in `CommandLineModule` that registers one `run_command` function tool. It follows the existing `Module.apply_to` / `Probe.add_modules` lifecycle and does not alter `Launch`, `Probe`, or existing module behavior. The module screens a single parsed argv, starts it without a shell, uses a fixed workspace root and a minimized environment, bounds time and captured output, and records one paired result for every tool invocation. This is a screened host capability, not an OS sandbox.

## Modified and created files

### Created: `launch/modules/command_line.py`

`CommandLineModule` public API:

- `CommandLineModule(workspace_root=None, *, timeout=30.0, popen_factory=None)`
  - Uses `./workspace` rooted at the host cwd by default; an explicit path may be supplied.
  - Accepts finite, positive real timeouts through 60 seconds; default is 30 seconds. Booleans, non-real values, zero/negative, NaN/infinity, and values above the maximum are rejected at construction.
  - Optional `popen_factory` is a host/test seam; it is not exposed as a tool argument.
- `apply_to(agent)` checks three reserved private config attributes before calling the base module attachment, then transfers workspace, timeout, and process-factory configuration only after base attachment succeeds. The attributes are not part of serialized probe state. This is necessary because the base module binds the concrete tool method to the probe rather than binding it to the module instance.
- `run_command(tool_args)` handles invalid argument shapes itself and returns a truthy result string for every normal outcome.

The class owns exactly one `run_command` schema with required string field `command` and `additionalProperties: false`. Its independent state is `command_history`.

Module-level helpers (rather than extra class methods) implement:

- `_parse_command` and `_tokenize_windows`: strict splitting without shell execution, control/substitution syntax rejection, malformed quoting rejection, and a Windows argv tokenizer.
- `_screen_invocation`: case-folded wrapper, fixed-directory, destructive, privilege/identity, direct-network/downloader/listener, and daemon/background policy checks. It includes `find -delete`, nested `xargs rm`, and destructive `git clean` options.
- `_validate_paths`, `_path_option_value`, `_looks_like_path`, and `_validate_one_path`: recognizable executable/path token, path-valued option and assignment checks; canonical resolution beneath the workspace detects traversal and existing symlink escapes. Windows absolute forms are rejected on non-Windows hosts and checked against the configured root on Windows.
- `_build_environment`: creates a new environment containing controlled `PATH=os.defpath`, `LANG=C`, and `LC_ALL=C`; Windows additionally receives `SystemRoot` only if available. It does not copy the host environment.
- `_read_bounded`, `_terminate_process`, `_render_result`, and `_execute`: shell-free `Popen`, `cwd` fixed to the resolved workspace, `stdin=DEVNULL`, independent stdout/stderr pipes, process-group/session setup, concurrent fixed-chunk drain with per-stream retained-byte caps, timeout cleanup, deterministic stdout-first combined 20,000-character output cap, and clear status/stream labels.
- `_record_attempt`: appends `[command, result]` together and removes only oldest whole pairs, keeping the newest 100. String inputs, including empty/whitespace-only inputs, are kept exactly; missing/non-string inputs use deterministic type/condition markers without stringifying the supplied object.

Python logs contain only an operation/outcome, result character count, and history pair count. They do not include command text, argv, output, environment, workspace, or state. User-facing error results contain no raw traceback or exception message. A process-start error identifies the exception type only.

### Modified: `launch/modules/__init__.py`

Imports and exports `CommandLineModule` in `__all__`, making `from launch.modules import CommandLineModule` available. No automatic attachment was added.

### Modified: `documentation/README.md`

Documents the module API, explicit opt-in example, bounded execution/environment behavior, sensitive state/diagnostic contents, and the distinction between screening and a security sandbox. Operators are told to use least privilege and external OS/container isolation when hard containment is required.

### Created: `documentation/03_implementation_notes.md`

This QA handoff, including changed-file inventory, design decisions, known limits, and specific verification scenarios.

## Design decisions and compatibility

- Kept all implementation helpers at module scope. `Module.apply_to` binds every callable on a concrete module class, including underscore-prefixed functions, so adding helper methods would silently enlarge the probe's bound method surface.
- Configuration is transferred to private probe attributes only after collision preflight and successful base attachment. No new constructor behavior or implicit tool registration was added to `Launch` or `Probe`.
- Used standard-library facilities only. No requirements or unrelated modules were changed.
- No shell is invoked (`shell=False`); no command chaining, quoting-based shell behavior, expansion, redirection, glob expansion, or startup files are evaluated. Inputs using screened shell/control characters are rejected before process creation.
- A fresh environment intentionally excludes inherited secrets and loader/injection variables. `SystemRoot` is the only Windows host variable allowlisted for process creation.
- Static path screening recognizes common path forms and option names but cannot infer every executable's argument grammar or paths an executable constructs internally. Permitted programs can run code, access host resources, and may create detached descendants; this module is not a sandbox.

## Deviations and verification status

- The architecture manifest proposed creating `tests/test_command_line.py`. Per the developer-stage boundary, comprehensive automated test expansion is left to the Stage 4 QA Engineer; no test file was added in this implementation stage. Existing tests were not modified.
- This tool-driven implementation environment exposed repository read/write/document tools but no shell or test-runner tool. Consequently Python compilation, imports, pytest, and child-process integration checks could not be executed here. QA should run the listed offline checks in the repository environment; do not use the interactive, API-backed `test.py` as a test suite.
- Windows command parsing uses a local ordinary-argv tokenizer and Windows process-group creation flag where available. Its quoting and process cleanup behavior require platform-specific QA. On POSIX, Windows drive/UNC absolute forms are rejected conservatively rather than reinterpreted as local filenames.

## QA verification scenarios

All tests should use temporary roots, avoid OpenAI credentials and real network access, and invoke the module directly or through a lightweight probe-shaped test double.

1. **Public registration and compatibility**
   - Import `CommandLineModule` from `launch.modules`; attach it to a fresh probe-shaped object and assert exactly one `run_command` schema, a callable handler, `required == ["command"]`, and `additionalProperties is False`.
   - Assert custom workspace, timeout, and process factory cross attachment; reserved-attribute collisions and normal module state/schema/method collisions fail before partial mutation.
   - Assert a probe without the module receives no command schema or handler; existing module attachment remains unchanged.

2. **Input and paired history**
   - Call with non-dict arguments, omitted key, `None`, a custom non-string object whose `__repr__` raises or contains a sentinel, empty string, and whitespace-only string. Verify no process factory calls, truthy results, exact string preservation, safe invalid markers, and exactly one complete pair per call.
   - Perform over 100 mixed attempts; verify flat even-length history, exact submitted string or safe marker at every even index, matching result at every odd index, and only newest 100 pairs.

3. **Single-command parsing and deny policy**
   - Verify ordinary quoted arguments form argv and execute without a shell.
   - Assert no spawn for semicolon, `&&`, `||`, pipe, redirects, backticks, `$()`, `$`/`%` expansion, newline, NUL, unbalanced quotes, background ampersand, shell interpreters/wrappers (including suffixed executable names), and `cd`/`pushd`/`popd`.
   - Table-test `rm`, `rmdir`, `unlink`, `shred`, `wipe`, `del`, `rd`, `erase`, `find ... -delete`, `xargs rm`, `git clean` destructive flag combinations, `mkfs`, `dd`, privilege/permission/user/group mutation commands, direct downloader/network/listener utilities, `python -m http.server`, PHP server mode, and daemon launch forms. Assert rejection before factory invocation.

4. **Workspace paths**
   - Exercise outside absolute and relative traversal paths in positional arguments, executable position, path-valued flags, combined short options, `--key=value`, and path assignments.
   - Test symlinks pointing outside the root, including a nonexistent leaf through the symlink, and a symlink remaining within the root. Skip only symlink creation cases unsupported by the host; retain other path checks.
   - On POSIX test Windows drive, UNC, and device absolute spellings are rejected before tokenization. On Windows verify absolute paths are compared with the resolved workspace and quoted argv forms remain valid.
   - Verify every launched process receives the resolved workspace as `cwd` even after a rejected `cd`-family attempt.

5. **Process environment and outcomes**
   - Inject a recording/failing factory; assert `shell=False`, `stdin=DEVNULL`, pipes, process-group/session configuration, controlled `PATH`, safe locale, no sentinel secret/loader variables, and no raw exception text in results.
   - Exercise a successful local command and a nonzero command writing both streams. Check exact status, stdout/stderr labels, and equality between returned result and paired state result.
   - Exercise a factory start exception and root creation/resolution failure; verify readable, truthy paired results without traceback.
   - Verify interactive stdin is unavailable and short timeout prevents blocking for the configured duration.

6. **Timeout, cleanup, and output bounds**
   - With a short-lived controlled child, verify timeout response and pair, direct-child termination, POSIX process-group cleanup, bounded cleanup wait, and available partial output. Guard platform-specific process-group expectations.
   - Generate more than 20,000 output characters across stdout and stderr, including multibyte UTF-8 and exact-boundary cases. Verify deterministic stdout-first prefix, combined captured payload at most 20,000 characters, explicit truncation notice, bounded history content, and replacement decoding for invalid UTF-8.
   - Exercise a descendant retaining pipe handles where feasible; verify joins remain bounded and output is marked truncated. Detached descendants that evade cleanup are outside the guarantee.

7. **Privacy and documentation**
   - Use caplog and sentinel command/argument/output/environment/root values to verify no sensitive values appear in command-module Python log messages. State may intentionally retain exact command and bounded output; diagnostic snapshots remain sensitive.
   - Confirm README usage remains opt-in and accurately states that path/command screening does not provide sandbox isolation.
