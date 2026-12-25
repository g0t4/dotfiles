# Tests

Put new tests beside the module they cover. Use `<module>_test.py` for Python,
`<module>_test.lua` for Lua, and `<topic>_experiment.<extension>` for exploratory scripts.

Use `just test` for root pytest and `just test-abbrs` for Xonsh abbreviations.
Run `just test` from Pip Rot and Slop Reel in their own environments.
Pip Rot also has standalone Qt checks. Run each in a fresh process with
`just smoke preview_test.py` or the appropriate test filename.

# CLI help

When adding or changing user-facing features in custom CLI tools, update
copyable help examples for the affected workflows. Group examples by what
the user is trying to do.

# Project commands

Run `just --list` in the project you're working on. Prefer an existing recipe
when it fits and inspect it with `just --show NAME`. When you find a useful
repeatable workflow, consider adding a short documented recipe to the nearest
justfile. Keep live or state-changing work explicit.
