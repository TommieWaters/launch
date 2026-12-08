# Open questions

1. **Should duplicate module attachment be allowed?** `Probe.add_modules()` currently accepts repeated modules, which can duplicate tool schemas and rebind methods. The existing decisions do not settle this behavior.

2. **Is a project-wide no-duplicate-filenames convention intended, and do package initializers count?** The current lead-developer response does not state such a convention, while the repository contains multiple `__init__.py` files. Clarify whether the convention exists and, if so, whether package initializer names are an exception.

3. **What Python and dependency versions are supported?** `requirements.txt` names the runtime dependencies but does not pin versions or declare a Python minimum. The source uses syntax and APIs requiring a modern Python version; document the supported baseline and dependency policy.