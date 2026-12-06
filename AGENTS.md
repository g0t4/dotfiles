# Tests

Put new tests beside the module they cover. Use `<module>_test.py` for Python,
`<module>_test.lua` for Lua, and `<topic>_experiment.<extension>` for exploratory scripts.

Run the root Python suite with `pytest`. Run Pip Rot and Slop Reel tests from
their project directories with their own dependency environments.

# CLI help

When adding or changing user-facing features in custom CLI tools, update
copyable help examples for the affected workflows. Group examples by what
the user is trying to do.
