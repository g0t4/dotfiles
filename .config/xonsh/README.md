# Xonsh configuration conventions

Use Python mode for configuration. Treat Xonsh shell syntax as an interactive
interface, not as the default configuration language.

## Wes prompt colors

The prompt's path, environment, and status accents use the Wes palette. Live
input starts with Xonsh's native colors and adopts the Wes Tree-sitter spans
after a short typing pause. It shares the lazy Neovim worker used by `cat`.
Set `$WES_XONSH_LIVE_HIGHLIGHT = False` to use native Xonsh input colors.

## Variables and environment

Use ordinary Python variables for state that exists only inside the shell
process:

```python
completion_timeout = 0.25
feature_enabled = True
```

Do not put `$` in front of Python-only variables. A `$NAME` is an environment
variable in Xonsh, not a general-purpose variable declaration.

Set environment variables explicitly through `XSH.env`:

```python
from xonsh.built_ins import XSH

XSH.env["EDITOR"] = "nvim"
XSH.env["MY_TOOL_HOME"] = "/path/to/tool"
```

This makes the export boundary visible in the code. Xonsh uses `XSH.env` when
constructing environments for child processes. With `UPDATE_OS_ENVIRON` enabled,
the same assignment is also synchronized into Python's `os.environ`.

`XSH.env` retains typed Python values inside Xonsh. Access through `$NAME` returns
the same typed value; conventional process-environment interfaces receive its
detyped string representation:

```python
import os
from pathlib import Path
from xonsh.built_ins import XSH

project_root = Path("/Users/wesdemos/repos/github/g0t4/example")
XSH.env["PROJECT_ROOT"] = project_root

assert XSH.env["PROJECT_ROOT"] is project_root
assert isinstance(XSH.env["PROJECT_ROOT"], Path)

# UPDATE_OS_ENVIRON mirrors the detyped value for ordinary Python libraries.
assert os.getenv("PROJECT_ROOT") == str(project_root)
assert isinstance(os.getenv("PROJECT_ROOT"), str)
```

The equivalent access in Xonsh syntax also retains the `Path`:

```xonsh
assert isinstance($PROJECT_ROOT, Path)
```

Child processes can only receive strings, so Xonsh detypes the value when it
constructs their environment as well. This is independent of
`UPDATE_OS_ENVIRON`; that setting controls the additional in-process mirror into
Python's `os.environ`.

Names ending in `PATH` are a special case in Xonsh: they normally match its
`EnvPath` type and detype to an OS-separated path string. Use a name such as
`PROJECT_ROOT` when the intended in-shell value is one `Path` object rather than
a path-list environment variable.

Do not use `$NAME = value` in committed configuration files. The `$` syntax is
fine for ad-hoc commands at the interactive Xonsh prompt, where its shell meaning
is obvious:

```xonsh
$EDITOR = "nvim"
echo $EDITOR
```

Do not use `os.environ` as the primary configuration API. `XSH.env` is the
authoritative environment for the shell; synchronization is intentionally from
Xonsh into `os.environ`.

Use uppercase names for environment variables and ordinary lower-case Python
names for internal state. This makes the boundary recognizable without reading
the assignment:

```python
request_timeout = 0.25
XSH.env["REQUESTS_CA_BUNDLE"] = "/path/to/ca.pem"
```

Register types for custom environment settings that must survive inheritance by
nested Xonsh processes:

```python
XSH.env.register("MY_FEATURE", type="bool", default=True)
XSH.env["MY_FEATURE"] = False
```

Without a registered converter, process inheritance turns values such as
`False` into strings.

## File and execution mode

Prefer `.py` files for shell configuration, including:

- environment setup;
- aliases and callable registration;
- event handlers and keybindings;
- filesystem operations;
- parsing and data transformation;
- invoking Xonsh or Prompt Toolkit APIs.

Prefer importable modules with explicit registration functions over repeatedly
executed fragments:

```python
from wes_example import register_example

register_example(XSH)
```

This gives normal Python import caching, clearer ownership, and focused tests.
Keep registration idempotent when a file may be reloaded interactively.

Use `.xsh` only when the file genuinely benefits from literal shell syntax, such
as a shell script built around pipelines, redirections, background jobs, or
Xonsh-specific command composition. Shell mode remains appropriate for ad-hoc
commands in the REPL.

When loading trusted configuration fragments that do not need `source` semantics
such as `$ARGS`, `$XONSH_MODE`, or temporary `__file__` values, execute them
directly instead of dispatching the `source` shell alias:

```python
source_text = config_file.read_text()
XSH.builtins.execx(source_text, "exec", XSH.ctx, filename=str(config_file))
```

## External commands

Use the narrowest execution mechanism that expresses the task:

1. Prefer an in-process Python API such as `Path.read_text()`.
2. Use `subprocess.run()` when an external executable is necessary.
3. Use Xonsh shell mode when pipelines, redirection, alias dispatch, or other
   shell composition provides real value.

This is primarily a clarity rule, but it also avoids measurable configuration
overhead. A shell command activates command resolution, argument expansion,
pipeline and proxy setup, redirection, process tracking, and shell events.

## Startup discipline

Keep top-level configuration deterministic and cheap:

- Do not launch subprocesses merely to discover static configuration.
- Defer optional discovery until the feature is first used.
- Import heavy or rarely used modules inside the function that needs them.
- Build collections such as PATH in memory and assign the environment once.
- Prefer targeted filesystem traversal and prune generated trees such as
  `.venv`, `node_modules`, `.git`, and `__pycache__` before descending.
- Cache stable discovery results with an invalidation rule instead of rescanning
  on every shell startup or prompt render.
- Keep diagnostics on-demand unless their startup check prevents immediate data
  loss or a security failure.

File organization is not a meaningful optimization target by itself. Empty or
comment-only rc files cost roughly a fraction of a millisecond each; keep related
configuration separated when that improves comprehension. Profile executable
top-level work before consolidating files.

## Practical review checklist

For new configuration, ask:

- Is this value Python-only? Use a normal Python variable.
- Must shell commands or child processes receive it? Use `XSH.env` explicitly.
- Must a custom value retain a type across nested shells? Register its type.
- Am I using `.xsh` only because the repository already contains `.xsh` files?
  Prefer `.py` for new configuration.
- Am I launching a command to do something available directly in Python? Use the
  Python API.
- Do I genuinely need shell composition? If yes, shell mode is appropriate.
- Is this import or discovery needed before the first prompt? If not, defer it.
- Am I assigning the same environment collection repeatedly? Build it locally
  and publish it once.

Apply these conventions prospectively. Existing `.xsh` configuration can be
migrated when it is already being changed or when profiling identifies a useful
reason; a wholesale rewrite is not required.

## Insert recent directories into commands

**Shift+Alt+Z** opens an FZF picker over the shared `z` directory history, ranked by
frecency. It replaces the path/query token at the cursor with a quoted absolute
path. Escape cancels without changing the command or cursor. It never changes cwd
or executes the command, and works anywhere an argument is useful, including both
sources and destinations of `cp` / `mv`.

For example, type `cp -R source-query destination-query`, place the cursor in each
query, and press Shift+Alt+Z to select that argument. Or use Shift+Alt+F for local
source files and Shift+Alt+Z for the destination. This first version picks
**directories**; it does not yet browse files inside a chosen history directory.
For a file in another recent directory, insert that directory, append `/`, and use
normal path completion. The existing file picker searches the shell's cwd.

The same Escape + uppercase-letter and enhanced terminal encodings used by
Shift+Alt+F are supported. Open a new Xonsh shell to load the binding.
The data comes from the existing Fish-z database shared with Xonsh/Pip Rot;
choosing a candidate does not record a visit or imply a successful copy.

Follow-up ideas:

- [ ] Browse/select files within a z-chosen source directory without changing cwd.
- [ ] Multi-select source files, then independently pick a z-backed destination.
- [ ] Separate successful-copy history for source and destination frecency. Capture
  resolved arguments and exit status at execution time; account for `cp` options,
  multiple sources, and partial failures. Do not infer success from picker choices
  or reparse arbitrary shell-history text as executable commands.
- [ ] Decide how copy-specific scores combine with ordinary directory visits.

Verification (2026-12-02): 16 focused picker tests passed, including the registered
Xonsh key handler, both `cp` argument positions, cancellation, unavailable history,
and terminal key decoding. A read-only live check queried 110 z directories and
selected through real FZF in filter mode; the physical key chord still needs a
terminal tryout. Run focused checks with:

```sh
WES_DOTFILES="$PWD" PYTHONPATH="$PWD/.config/xonsh/lib:$PWD/xonsh" PATH="$PWD/.venv/bin:$PATH" \
  .venv/bin/pytest -q .config/xonsh/lib/wes_recent_directories_test.py tests/xonsh/fzf_pickers_test.py
```

The broader root suite was interrupted after stalling: 611 passed, 49 failed,
3 errors, 1 skipped. Observed problems include missing `nvim`, live model capability
tests, and an undefined `sed_command` in `rc.d/processes.py`; those were outside
this picker change and were not repaired here.

## Project abbreviations

Type a prefix and use the usual abbreviation completion or picker. Expanding a
trigger puts an editable command on the line. Discovery never runs a recipe.

| Nearest file | Example trigger | Expansion |
| --- | --- | --- |
| justfile recipes and aliases | `just_test` | `just test` |
| package.json scripts | `run_test:unit` | `npm run test:unit` |
| pyproject.toml [project.scripts] | `py_view_trace` | `uv run view_trace` |
| GNUmakefile, makefile, Makefile | `make_test` | `make test` or `make -C ../.. test` two levels down |

Each source searches ancestors independently. A nested web app can contribute
npm scripts while keeping the parent Makefile targets. Explicit abbreviations
win ties. Only simple literal names are supported. Make discovery reads literal
rules and `.PHONY` declarations, skipping recipes, includes and computed names.

Install Just with `brew install just` on macOS. Run `just --list` in a project
and `just --show test` to inspect a local recipe. The worker uses
`just --dump --dump-format json` to discover public recipes and aliases.
A child with `set fallback` inherits missing names from its parent. This
also works when the parent isn't visible in the child's `just --list`.
Inspect inherited recipes from their owning directory. If you edit an imported
file, run `project-abbr refresh` to invalidate the cached parse.

On startup and each directory change, the registry swaps in the last snapshot
for that directory, or an empty tuple on a first visit. A single worker checks
for changes, reuses unchanged parsed files and publishes one complete result.
Cached entries can briefly reflect an older file. Each request has a generation
number, so even a return to the same path invalidates the earlier request.

To reload after editing a manifest and wait for the new commands, run

```xonsh
project-abbr refresh
```

To clear generated entries and both caches until the next cd or refresh, run

```xonsh
project-abbr flush
```

To add a source, define a text parser yielding names in
`lib/wes_project_abbreviations.py` and add a `Source` to `SOURCES` with `from_text(parser)`.
The command can be a string or a function of the current directory and
manifest path.
Keep parsers side-effect free. Anything needed by the very next command,
including virtual environment activation, belongs in a synchronous hook.
