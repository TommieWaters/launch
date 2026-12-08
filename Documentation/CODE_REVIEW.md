# Code review findings

## Open

### Duplicate module attachment behavior is undefined

**Files/symbols:** `launch/launch/probe.py`, `Probe.add_modules`; `launch/launch/modules/module.py`, `Module.apply_to`

There is no duplicate-module attachment check. Attaching a module more than once extends `tool_schema` repeatedly and rebinds its methods. The lead-developer decisions address state-key precedence and manual naming discipline, but do not specify whether repeated attachment is supported or should be rejected. Decide the intended contract before changing this behavior.