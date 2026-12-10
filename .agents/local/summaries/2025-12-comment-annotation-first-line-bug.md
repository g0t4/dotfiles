# Comment annotations don't highlight on the first line (upstream treesitter bug)

**Status:** SUPERSEDED — fixed 2026-12-10 in commit `c13e71218`. The "upstream"
diagnosis was incomplete: the trigger is query STRUCTURE (multiple alternatives in one
`[...]` block make `#match?` silently fail on row 0), not an unfixable nvim bug —
single-alternative blocks per capture color the first line fine. Also: a `(#set!)` in
the same pattern as a `(#match?)` disables filtering entirely. Full story, verification
recipes and probe cheat-sheet: `.agents/recaps/2026-12-10-markdown-comment-annotations.md`.

## Symptom

A `@comment_*` annotation (`TODO`, `***`, `PRN`/`FYI`, `!`, `?`, `%%`) placed on the
**first line of a file** gets no annotation highlight. The identical marker on any
later line highlights correctly. Adding more lines above it doesn't help — what
matters is that the comment is the *first node* in the tree, i.e. it starts at row 0.

## Repro

No user config involved (`-u NONE`), real query from `~/.config/nvim/queries`:

```sh
nvim --headless -u NONE -i NONE -n -S /tmp/repro.lua
```

```lua
-- /tmp/repro.lua
local query = vim.treesitter.query.get("lua", "highlights")
local source = "-- TODO here\nlocal x = 1\n-- TODO here again\n"
local parser = vim.treesitter.get_string_parser(source, "lua")
parser:parse(true)
for id, node in query:iter_captures(parser:parse()[1]:root(), source, 0, -1) do
  local capture = query.captures[id]
  if capture:find("comment_", 1, true) then
    print(capture, node:start()) -- only ever: comment_todo  2
  end
end
vim.cmd("qa!")
```

Expected `comment_todo` at rows 0 and 2; observed only at row 2.

Measured with the real query, marker on row 0 vs row 2:

| first-line marker        | captures found                            |
| ------------------------ | ----------------------------------------- |
| `-- TODO here`           | `comment_todo@row2` (row 0 missing)       |
| `-- PRN note`            | `comment_prn@row2` (row 0 missing)        |
| `-- *** section`         | `comment_asterisks@row2` (row 0 missing)  |
| `-- ? question`          | `comment_single_question@row2` (missing)  |
| `-- %%%% cell`           | `comment_cell_divider@row2` (row 0 missing)|
| `-- TODO! here`          | `comment_todo_bang@row0` ✅ (bangs work)  |
| `-- !!! bang`            | `comment_triple_bang@row0` ✅             |

So this is **all** annotation captures, not just TODO/FYI (the guess recorded in
`queries/shared/highlights.scm`), and the `_bang` variants are the only ones that
survive on line 0.

## Ruled out

- **Not the regexes.** A throwaway two-pattern query in a temp runtimepath reproduces it.
- **Not `(#set! priority 200)`.** Adding the directive to the TODO block changes nothing.
- **Not cross-block poisoning.** Deleting the entire TODO block leaves PRN broken on
  line 0; each alternation block fails independently.

## Root cause (hypothesis, evidence-backed)

`runtime/lua/vim/treesitter/query.lua`, `Query:iter_captures()`:

```lua
local match_id, pattern_i = match:info()
if match_id <= highest_cached_match_id then
  metadata = match_cache[match_id]        -- (A) stale hit: same pattern index, other node
end
...
if not self:_match_predicates(predicates, pattern_i, captures, source) then
  cursor:remove_match(match_id)           -- (B) drops every pending match of that index
  ...
  return iter(end_line)
end
```

Match ids come from the pattern index, so all matches of one pattern — including the
alternatives of a `[ altA altB ]` group — share an id. Consequences:

- (B) when the first alternative's predicate fails, `remove_match` also discards the
  *valid* alternative's match for that node → nothing highlighted on row 0.
- (A) a cached predicate result can be reused for a different node, which is why
  restructuring the query misbehaves in the opposite direction (see below).

The editor uses this exact function: `runtime/lua/vim/treesitter/highlighter.lua`
calls `query():iter_captures(...)` per visible range, directly beside an upstream
`TODO(lewis6991): Creating a new iterator loses the cached predicate results for
query matches.`

## What NOT to do

Unwrapping each `[ … ]` group into separate top-level patterns (regexes byte-identical)
does make row 0 match — but then **every** capture matches **every** comment at every
row (`comment_todo_bang` on a plain `TODO`, `comment_prn` on `***`, …), i.e. symptom (A)
in full force. Don't ship that rewrite.

## Options for later

1. File upstream with the repro above (self-contained, `has:repro`-able). Nothing
   changes locally in the meantime.
2. Move annotations out of treesitter predicates: a `BufRead`/`TextChangedI` pass that
   regex-scans comment lines and applies `nvim_buf_add_extmark` at our own
   `vim.hl.priorities` (100/200/300 convention). Deterministic, fixes row 0, removes
   the bang/non-bang overlap guessing from the query comments, and is plenary-testable.
   Bigger change; would retire ~40 lines of `#match?` incantation.

## Notes

- Investigated 2025-12 on Neovim 0.12.5 (nix store build).
- Related work in this repo: the `@comment_*` hlgroups now come from `palette.yaml`
  `comment_*` roles via `wes_syntax_colors.apply_comment_annotations()`
  (`comment-highlights.lua` is only a thin caller).
- Headless gotchas hit while investigating: `vim.api.nvim__get_hl_defs()` and
  `vim.treesitter.start()` hang headless with the full config; string-parser probing
  (`vim.treesitter.get_string_parser` + `query:iter_captures`) is the reliable route.
  `wes/syntax/neovim_highlight.py` (the preview bridge) already uses that approach.
