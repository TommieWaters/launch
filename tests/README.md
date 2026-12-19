# Tests

This directory contains pytest tests for the `launch` package. The tests are organized by behavior rather than by the API-driven top-level `test.py` script.

## Running the tests

From the project root (`launch0.03`):

```sh
python -m pytest
```

If pytest is not installed in your environment, install it separately from the runtime dependencies:

```sh
python -m pip install pytest
```

Run a single file or test while developing:

```sh
python -m pytest tests/test_small_modules.py
python -m pytest tests/test_module.py -k collision
```

The test suite must not require an OpenAI API key, network access, a browser, or interactive input. Tests should use monkeypatches, fakes, and pytest's `tmp_path` fixture for any process, filesystem, or configuration behavior. Do not use the root-level `test.py` as a test module: it starts a real model-driven interactive probe and may make API calls.

## Layout and coverage roadmap

- `test_small_modules.py` — `ChainOfThought`, `Chat`, and `Documents` behavior.
- `test_objective.py` — objective parsing, creation, and editing.
- `test_module.py` — module attachment, collision checks, state/schema/prompt registration, and `Goal_complete` integration with a probe-like object.
- `test_file_system.py` — workspace path handling, reads/writes, listing, ignored directories, and symlink behavior.
- `test_command_line.py` — validation/policy checks, workspace cwd and venv selection, execution/output handling, timeout cleanup, and history limits using a fake process where practical.
- `test_launch.py` — `Launch.init_probe` argument forwarding without constructing a real API client.
- `test_probe.py` — probe assembly, request/tool dispatch and history behavior using mocked OpenAI Responses objects.

The roadmap is incremental: each file can be implemented and run independently. Keep tests focused on observable behavior and public contracts; use a small number of private-helper tests only where that helper encodes a critical safety boundary that is difficult to reach otherwise. If a test uncovers a suspected defect, confirm the intended behavior before changing production code. Update this guide as coverage is added or project structure changes.

## Safety and isolation conventions

- Patch `input()` in `Chat` tests; never wait for a person.
- Do not construct a real API request. Patch the OpenAI client boundary in probe tests.
- Command-line tests should use a fake `Popen` or monkeypatch and a temporary workspace. Never invoke destructive commands or depend on host files.
- Filesystem tests should construct `FileSystem(root_dir=tmp_path)` and keep all writes below that root. Symlink-specific tests may be skipped on platforms that cannot create symlinks.
- Assertions should check stable results and state transitions, not log formatting or other incidental implementation details.
