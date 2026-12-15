Specification: Command Execution Module (CommandLineModule)
1. Overview & Purpose

This module gives the AI agent controlled shell/command execution within the workspace directory so it can run test suites, linters, builds, and inspection commands and read their outputs.
Core Design Principles

    Workspace confinement: All commands execute inside the workspace root and must not escape or target paths outside it.

    Defense in depth: Path confinement is necessary, not sufficient—commands must also be vetted against destructive operations, privilege escalation, and network/external abuse.

    Single tool surface: Expose one tool function schema and one primary method on the module class (e.g., run_command) that takes a command string and returns formatted command output.

    Alternating state log: Maintain module state as a flat list in alternating [command, output, command, output, ...] order, matching the pattern of stateful modules in modules/.

2. Mirroring Existing Modules (modules/)

Your coding agent should inspect modules/—especially the file system module—and mirror the repository's existing conventions for:

    Base class & lifecycle: How modules are subclassed, initialized with workspace/config context, registered with the agent, and reset/serialized.

    Path resolution & boundary checks: How the file system module resolves paths relative to the workspace root and blocks traversal (.., symlinks pointing outside the workspace, absolute paths outside the workspace).

    Tool schema format: How function/tool declarations (name, description, parameters, required fields) are defined and wired to class methods.

    State management: How per-instance state is stored, updated, retrieved, or persisted across turns.

3. Module Naming & Public Interface

    Suggested name: CommandLineModule (file: modules/command_line.py or modules/cmd.py, matching repo casing/naming conventions).

    Tool name: run_command

    Class method: run_command(self, command: str) -> str (or the repo's standard tool-handler signature).

Tool Input & Output Contract

    Input: command (string, required) — The shell/CLI command to execute inside the workspace.

    Output: A string containing the command execution result (typically stdout, stderr if non-empty, and exit status/code so the agent can tell if tests passed or failed), plus a clear error message if the command was blocked, timed out, or failed to start.

4. State Model: Alternating Commands and Outputs

The module instance state is a single list ordered strictly as:
Plaintext

[
  "<command_1>",
  "<output_1>",
  "<command_2>",
  "<output_2>",
  ...
]

Rules for Updating State

    Append in pairs (or strictly alternating): Every executed (or attempted/blocked) command appends the command string, followed immediately by its corresponding output/result string. Never append a command without a paired output.

    Cap / bound history if needed: If the repo enforces state size limits or truncation on other modules, apply the same pattern (keeping pairs intact so indices stay aligned: even index = command, odd index = output).

    Sanitize sensitive values if applicable: Avoid storing secrets/tokens in state if your agent/security layer redacts environment variables or sensitive flags.

5. Security & Best Practices Guardrails

Because the AI already has file read/write access in the workspace, command execution expands its blast radius to arbitrary code execution inside that workspace. Enforce all of the following:
A. Workspace Confinement (No Escaping via cd or Paths)

    Fixed working directory (cwd): Always spawn subprocesses with cwd = workspace_root (resolved via .resolve() / realpath).

    Block directory escape attempts: Reject or block commands attempting to cd outside the workspace (e.g., cd .., cd /, cd ~, cd $HOME, pushd/popd to external paths). Even for cd <subdir>, validate that the target resolves strictly inside workspace_root.

    Detect out-of-workspace paths in arguments: Inspect/parse tokens where practical to catch absolute paths outside workspace_root (e.g., /etc/..., /tmp/..., C:\...) or .. traversals that resolve outside workspace_root.

    Symlink check: Ensure symlinks inside the workspace cannot be used to read/write/execute outside the workspace boundary.

B. Block Destructive & Delete Commands

    No destructive deletion: Block commands that remove or wipe files/directories/databases/git state destructively, such as:

        rm (especially with -r, -rf, -fr, or targeting broad/parent paths)

        rmdir, unlink, shred, wipe, del, rd, erase

        find ... -delete or xargs rm

        Destructive git/system commands if applicable (e.g., git clean -fd, mkfs, dd)

    (Note: If files need to be removed during development, prefer handling deletions through controlled application logic or explicit human approval rather than raw shell delete commands.)

C. No Root or Privilege Escalation

    Never run as root in production/agent execution where avoidable; run as a non-privileged user.

    Block privilege escalation & user/permission abuse: Reject commands starting with or invoking sudo, su, doas, pkexec, runas, chown, chmod (especially 777 or setuid/setgid +s), or user/group management commands.

D. Subprocess Execution Hygiene

    Avoid shell=True when possible (or strictly constrain): Prefer passing argument lists (shlex.split(command)) to subprocess.run without shell=True to reduce shell injection, command chaining (;, &&, ||, |, `...`, $(...)) abuse, and glob/expansion surprises. If shell features are needed for specific test runners, validate every segment/operator carefully.

    Timeouts: Enforce a strict execution timeout (e.g., 30–60 seconds, configurable) so hanging tests or infinite loops cannot stall the agent. Terminate the process group cleanly on timeout.

    Output size limits: Truncate overly large stdout/stderr (e.g., > 10,000–20,000 chars) with a clear truncation notice so huge test logs don't blow up the context window or state list.

    Clean environment variables: Pass a minimal/sanitized os.environ rather than leaking host secrets or arbitrary LD_PRELOAD / PATH hijacking variables.

    No background daemons or network listeners/exfiltration: Guard against backgrounding (&, nohup) or risky network/download/shell-pipe patterns (curl ... | sh, wget, nc, reverse shells) as appropriate for your environment.

6. Suggested Implementation Checklist for the Coding Agent

    Inspect modules/ (especially the file system module) to match base classes, imports, typing, error types, and registration patterns.

    Implement CommandLineModule with:

        workspace_root resolution and validation helper

        Command validator (blocks rm/delete commands, privilege escalation, workspace escapes, etc.)

        run_command(command: str) -> str executing with cwd=workspace_root, timeout, and output truncation

        state: list[str] storing alternating [command, output, ...]

    Define the run_command tool schema and register it with the agent alongside the file system tools.

    Write unit tests covering:

        Running a normal command (e.g., pytest / npm test / ls) and verifying alternating state entries

        Blocking rm -rf, cd .., /etc/... paths, and sudo

        Command timeout and large output truncation
