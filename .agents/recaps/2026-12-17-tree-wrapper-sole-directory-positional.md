# Recap: `tree` wrapper — path positionals, `fd` semantics opt-in

## Goal

Stop leaking `fd`'s argument order into the `tree` wrapper
(`tools/wes_package/tools/tree`). `fd`'s usage is `fd [pattern] [path]...`, so
`tree ~/.local` searched the cwd for entries *named* `~/.local` — useless for
"show me what's in here". Target end state (user's words): positionals are
**paths**, and `fd`'s pattern behavior is opt-in via an explicit flag.

## Work completed

### 1. First attempt — sole-directory carve-out (superseded)

- `7f25d0d70` — `_expand_sole_directory_argument`: rewrite only when
  `len(argv) == 1` and `os.path.isdir(argv[0])` → `[".", argv[0]]`.
- `be8ce0913` — replaced with `_insert_match_all_pattern_for_sole_directory` +
  `_positional_argument_indices`: counted fd positionals (skipping flags and
  value-taking flags) so `tree -H dir` worked too.
- Both worked, but kept the "sometimes pattern, sometimes path" heuristic the
  user disliked. **Both functions are gone; do not resurrect them.**

### 2. Final design — paths by default, `fd` order when a pattern flag is present

- `42757e63e` in `tools/wes_package/tools/tree/__main__.py`:
  - `_scan_fd_arguments(fd_args) -> _ScannedFdArguments` (NamedTuple:
    `positional_indices`, `has_pattern_mode_option`, `redefines_positionals`).
    One walk: skips flags and the value of value-taking flags, treats everything
    after `--` as positional, handles `--flag=value` and bundled shorts (`-Hg`);
    long options are matched **whole** so `--exclude`/`--ignore-contain` don't
    false-positive on pattern-mode letters.
  - `_FD_PATTERN_MODE_OPTIONS = {"F", "g", "--exact", "--fixed-strings",
    "--glob", "--regex"}` — short spellings stored as bare letters so `-Hg`
    matches. **This was the first bug: storing `"-g"` made `-g` undetected.**
  - `_path_mode_fd_args(fd_args)`: if a pattern-mode flag or a positional-
    redefining flag (`-x/--exec`, `-X/--exec-batch`, `--search-path`) is
    present, return the args untouched (fd owns order). Otherwise every
    positional must be an existing directory (`os.path.isdir`, symlinks
    followed) or it raises `ValueError` with a hint; then `.` is inserted before
    the first positional (`tree a b` → `fd . a b`). `.` as the first positional
    is left alone — it already occupies fd's pattern slot.
  - `run()` calls `_path_mode_fd_args` inside the existing `try`, so the hint
    prints as `tree: <message>` with exit code 2.
- Behavior table (all verified live):

  | command | result |
  |---|---|
  | `tree` / `tree .` | cwd tree |
  | `tree ~/.local`, `tree -H dir`, `tree --max-depth 2 src` | that directory |
  | `tree tools tests` | both dirs (`fd . tools tests`) |
  | `tree -g '*.py' src`, `tree --regex txt ~/project` | fd order, verbatim |
  | `tree --regex subdir .` | pattern reading, even for a dir name |
  | `tree txt` | exit 2: `'txt' is not a directory; to search entry names use tree --regex txt` |
  | `tree -x ls dir`, `tree --search-path dir` | passed through untouched |

### 3. Abbrs

- `772725698` in `fish/load_last_interactive_only/files-specific.fish`: added
  the `treet*` family next to the existing depth abbrs —
  `treetb/c/d/e/f/l/p/s/x` → `tree --type <kind>`, mirroring the `fdt*` family
  in `fish/load_last_interactive_only/files-search-specific.fish:230-239`.
  Verified: all 9 load, appear in `abbr --list`, no collisions.
- Existing `tree2`/`treed2` regex abbrs (`tree\d+` → `tree --max-depth N`,
  `treed\d+` → `tree --type dir --max-depth N`) were **kept unchanged**.
- **`tr\d+` was rejected**: `network-specific.fish:2` already has
  `abbr tr6 'traceroute -n -6'` (plus `trace1`), so a regex `tr\d+` would have
  two candidates for that token.

## Current state

- All on `master` (branch `tree-path-semantics` was fast-forward merged and
  deleted): `7f25d0d70`, `be8ce0913`, `42757e63e`, `772725698`. Working tree
  clean.
- `tools/wes_package`: **59 passed** via `uv run --with pytest python -m pytest
  tests -q`. No failures, no known-broken tests in that suite.
- `tree` is an *editable* install (`uv tool install --editable .`), so master's
  code is the live command.
- User has adopted the design ("I love it... this all makes sense now") but has
  not yet lived with the `tree txt` → error migration for long.

## Next steps (priority order)

1. Live use. The one real cost: a bare `tree txt` no longer searches — it errors
   with a hint. If the hint feels noisy, options are to only hint when the arg
   looks filter-shaped, or to drop the hint after a while.
2. Decide the `treetd` vs `treed2` overlap (dirs-only vs dirs+depth) — left as
  -is deliberately, mirroring the fd side.
3. Unrelated and untouched: fish `treeX`/`treedX` are the only tree abbrs; zsh
   has no tree abbrs (only a stale comment in
   `zsh/universals/3-last/files-specific.zsh:32`); `pwsh/helpers/misc-helpers.ps1`
   has its own `function tree()`.

## Gotchas & constraints

- `fd` 10.5.2: first positional is a *pattern*; `--regex` exists purely to
  override `--glob` (it's the default otherwise) — the user hadn't known it
  existed, and it's now tree's documented "I mean a filter" signal.
- `fd ./` errors ("pattern contains a path-separation character") but `fd . ./`
  works; `fd . .` works and prefixes results with `./`, which is why `tree .`
  skips the insertion.
- `tree ./` renders a `.` root node while `tree .` renders none — fd's own path
  formatting, not tree's logic. Normalizing treeify's root label was floated,
  never requested.
- The wrapper shells out to bare `fd`, so the interactive fish `fd` function
  (which adds `--hidden`) does NOT apply: dotfiles inside the searched dir stay
  hidden and `.gitignore` rules apply. Pre-existing.
- A symlink to a directory as a search root is descended into even without `-L`.
- Running tests: `tools/wes_package/.venv` has no pytest → use
  `uv run --with pytest python -m pytest tests -q` from `tools/wes_package`. A
  stray `VIRTUAL_ENV=.../mcp-server-commands/.venv` prints a harmless
  "does not match the project environment path" warning.
- Ruff is not enforced here (pre-existing `I001`, `PLW1510`; `ruff format` would
  rewrite existing assertions). Self-imposed: keep `tools/tree/__main__.py` and
  `tests/tree_cli_test.py` ≤88 cols.
- In this environment `rg` is wrapped to always print line numbers, which broke
  a `fish -c` one-liner that fed `rg -n` output back into `eval` — use `grep`
  for that kind of check.
- User preferences: name intermediate booleans for intent
  (`is_existing_directory`, `is_pattern_mode_option`); present trade-offs as a
  table with a recommendation; commit without being asked; author
  `qwen<wes.mcclure+qwen@gmail.com>`.
