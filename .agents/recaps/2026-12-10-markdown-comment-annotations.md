# Recap: TODO/FYI/PRN comment annotations in markdown (+ first-comment color bug)

**Date:** 2026-12-10 · **Status:** DONE & committed (`c13e71218`), with open threads below
**Supersedes/updates:** `.agents/local/summaries/2025-12-comment-annotation-first-line-bug.md`
(that summary blamed "upstream treesitter, no fix applied" — see *Finding 1*: it's a query-
structure interaction, and it IS fixed now)

## TL;DR

Markdown files got the same `@comment_*` annotation colors as python/lua/etc.
(TODO amber, TODO! amber-bg badge, FYI/PRN mint, `***` orchid, `!!!` rose, `???` sky),
the long-standing "first comment on line 1 never colors" bug is FIXED, and the lua
annotation patterns were deduped into `queries/shared/`. Committed as `c13e71218`:

- **new** `queries/html/highlights.scm` — `; extends` + `; inherits: shared`
- **restructured** `queries/shared/highlights.scm` — one single-alternative `[...]`
  block per capture (was: multi-alternative blocks)
- **deduped** `queries/lua/highlights.scm` — inline patterns removed, now
  `; inherits: shared`
- (a `queries/markdown/highlights.scm` was created mid-hunt and DELETED — see *Finding 3*
  for why markdown can't have one)

## Wes's verification methodology (follow this when resuming)

1. **Scientific method, always**: reproduce the EXISTING behavior (colors in python,
   the gap in markdown) with measurements BEFORE changing anything. Then change.
   Then re-measure. ("We follow the scientific method here b/c we are awesome!")
2. **See the new colors before finishing** — don't stop at "the query compiles".
   Verify at the highlighter/capture level, and ideally at the pixel level.
3. **Amending shared queries? Verify every inheriting language still works**
   (python, lua, bash, toml, fish, yaml, ... the 15 `; inherits: shared` files).
4. **Avoid redundancy — but "just make sure its redundant"**: dedupe only after
   proving the deduped result is equivalent (before/after measurement).
5. **No ambiguity in code**: name your locals (`local is_blank_line = line:match(...)`)
   so intent is explicit; same spirit applies to query files — comment WHY, not just WHAT.
6. Commit with `--author="qwen<wes.mcclure+qwen@gmail.com>"`.

## How to verify (the reliable probes, and the ones that lie)

### Reliable

- **Fresh headless nvim with the real config** — the ground truth for "what a restart
  will show". The LIVE session's query cache goes stale (see *Finding 4*), so don't
  trust live-session probes for query changes:

  ```sh
  nvim --headless -c "luafile /tmp/mdcolor/headless_test.lua"
  ```

  Pattern (see `/tmp/mdcolor/headless_test.lua`, `regress.lua`, `hlresolve.lua`,
  `final_check.lua` — fixtures in `/tmp/mdcolor/`, safe to delete anytime):

  ```lua
  vim.cmd('edit /tmp/mdcolor/annot.md')
  local buf = vim.api.nvim_get_current_buf()
  vim.treesitter.start(buf)
  vim.wait(800, nil, 100)  -- pump the loop so async highlight/parse settles
  for row = 0, 12 do
    for _, c in ipairs(vim.treesitter.get_captures_at_pos(buf, row, 5)) do
      local hl = vim.api.nvim_get_hl(0, { name = '@' .. c.capture, link = false })
      print(row, c.capture, hl.fg, hl.bg, c.metadata and c.metadata.priority)
    end
  end
  ```

- **`vim.inspect_pos(buf, row, col)`** — what the HIGHLIGHTER actually applies
  (captures + resolved `hl_group`), the closest programmatic thing to "what renders".
  Note it takes positional args `(bufnr, row, col)`, and `pos.treesitter` is a FLAT
  list of `{capture, hl_group, lang, metadata, ...}`.
- **hl-group resolution**: `vim.api.nvim_get_hl_id_by_name('@comment_todo.html')` then
  `nvim_get_hl(0, {id=...})`. Captures from an INJECTED language resolve to
  `@<capture>.<lang>`; nvim's C layer auto-resolves the suffixed group to the base one
  (verified: `@comment_todo.html` -> `#e5c07b`, `@comment.html` -> `#707a8f`).
- **Pixels**: `screencap` (returns a PNG path) + `magick <png> -crop WxH+X+Y +repage
  -resize 200% out.png` then view it. In md buffers set `vim.wo.conceallevel = 0`
  locally first or render-markdown hides the comments (see *Finding 6*).

### Probes that LIE (don't waste time on these again)

- `vim.api.nvim_buf_get_extmarks(..., {details=true, type='highlight'})` returned ZERO
  hl extmarks even on buffers that visibly render colors (nvim 0.12 stores TS
  highlights somewhere this API doesn't expose).
- `vim.fn.synID()/synIDattr()` — empty for treesitter-highlighted text.
- `vim.treesitter.query.parse(lang, src)` standalone queries with `(#match?)`
  predicates — predicate node off-by-one (each capture's predicate evaluated against
  the NEXT node's text). Only trust FILE-loaded queries (`query.get`).
- `get_captures_at_pos` / `inspect_pos` in the LIVE session after editing query files
  — stale memoized cache (see *Finding 4*); force `vim.treesitter.query.get:clear()`
  first, or just use headless.

### Forcing the live session to see query changes

```lua
vim.treesitter.query.get:clear()  -- clears the memoize cache; then :edit the file fresh
```

The cache only self-clears on `runtimepath` OptionSet. Per-highlighter `_queries`
cache also exists, so reopen buffers (new buffer = new highlighter = fresh query).

## Findings (the hunt knowledge)

1. **First-comment (row 0) color bug — FIXED, not upstream-unfixable.** Root cause:
   MULTIPLE alternatives inside one alternation block (`[ (comment) @a (#match?..)
   (comment) @b (#match?..) (#set! priority 200) ]`) make the `#match?` predicates
   silently fail for nodes on row 0. One alternative per block works on row 0.
   (The old summary's `-u NONE` repro used the real multi-alternative query, so it
   observed the same bug and misattributed it to upstream.)
2. **`(#set! ...)` in the SAME pattern as `(#match? ...)` disables the filter** —
   every line matches every pattern (verified in file-loaded queries AND standalone).
   The priority directive must be a separate element: block-level inside `[...]`,
   never inline next to the filter predicate.
3. **Markdown grammar has no `(comment)` node.** `<!-- ... -->` block comments parse
   as `(html_block)`; inline comments inside paragraphs parse as scattered
   punctuation chars with NO node at all (inline comments remain uncolorable).
   Consequences: (a) `; inherits: shared` in a markdown query = COMPILE ERROR
   `Invalid node type "comment"`; (b) `#match?` misbehaves on `(html_block)`
   (injection SOURCE nodes) — predicates evaluate against wrong text.
   **The fix that works:** the bundled `queries/markdown/injections.scm` injects every
   `html_block` as html; the html grammar's `(comment)` node covers `<!-- ... -->`
   with correct text. So `queries/html/highlights.scm` (`; extends` + `; inherits:
   shared`) colors markdown comments through the injection — and standalone `.html`
   files too. Markdown needs no query file of its own.
4. **Query cache**: `vim.treesitter.query.get` is memoized; cleared ONLY on
   `runtimepath` change. Mid-session query-file edits are invisible until
   `vim.treesitter.query.get:clear()` (or restart). This caused several hours of
   "the query is broken!" confusion.
5. **Priority**: annotations use `(#set! priority 200)` (convention: 100 bundled,
   200 shared/user, 300+ language-specific) so they beat the injected/plain
   `@comment` (100) on the same range. Verified via `c.metadata.priority` in
   `get_captures_at_pos`.
6. **render-markdown.nvim HIDES html comments in md buffers**: it sets
   `conceallevel=3` window-local and places a full-line `conceal=""` extmark over
   `<!-- ... -->` (namespace name resolves to `render-markdown.nvim`). anti_conceal
   shows it on the cursor line. Wes may want to revisit that plugin config — untouched
   by this change. To see comments for testing: `:setlocal conceallevel=0`.
7. **False-positive class** (accepted, matches existing `(comment)` behavior): any
   block-level html containing TODO/FYI/PRN lights up (html_block is wider than a
   comment node). Patterns are uppercase so casual html stays untouched.

## How the mechanism fits together (resume map)

- Colors live in `tools/wes_package/wes/syntax/palette.yaml` (`comment_*` roles) and
  are applied by `lua/non-plugins/wes_syntax_colors.lua` (`apply_comment_annotations`
  sets `@comment_*` groups; badges = role color as bg + palette background as fg).
- Capture definitions live in `~/.config/nvim/queries/` (symlink to this repo's
  `.config/nvim/queries/`): `shared/` (patterns, inherited by 15 langs + lua + html),
  per-language `highlights.scm` files (`; extends` [+ `; inherits: shared`]).
- A capture only works where the grammar has the node type: `(comment)` everywhere
  except markdown; markdown comments ride the html injection.
- Highlight groups for injected languages get `.lang` suffixes at apply time; nvim
  resolves suffixed -> base automatically.

## Open threads / next steps

- [ ] **Pixel confirmation in Wes's live session**: never got a clean screenshot of
      the new md colors (live window layout entangled; render-markdown conceal).
      Headless capture+group+priority chain is verified; python renders via the same
      mechanism Wes sees daily. Quick check for Wes: open any md with a
      `<!-- TODO x -->` block line, `:setlocal conceallevel=0`, look for amber.
- [ ] **render-markdown concealment** of html comments (Finding 6) — Wes's call.
- [ ] **Inline comments** (`text <!-- TODO --> text`) still uncolored: no node in the
      grammar. Would need a grammar change or a pre-parse trick; deemed out of scope.
- [ ] **Wes's unsaved note buffer**: he typed a message into the buffer for
      `/private/tmp/mdcolor/test.md` (unsaved!). Copy preserved at
      `/tmp/mdcolor/user-note.txt`: "yes you may avoid redundnancy just make sure its
      redundant! We follow the scientific method here b/c we are awesome!"
- [ ] Test fixtures `/tmp/mdcolor/` (`annot.md`, `row0.md`, `test.py`, `probe*.py`,
      `probe7.lua`, `t.sh`, `t.toml`, `headless_test.lua`, `regress.lua`,
      `hlresolve.lua`, `final_check.lua`, `synid_check.lua`) — reusable or delete.
- [ ] Old summary `.agents/local/summaries/2025-12-comment-annotation-first-line-bug.md`
      status line updated to point here (fix landed); its "upstream" claim is
      superseded by Finding 1.
- [ ] Possible upstream bug report: nvim 0.12.5 `#match?` + multi-alternative query
      blocks on row 0, and `(#set!)`+`(#match?)` in one pattern — both now worked
      around in-query, but upstream-quality repros exist (`-u NONE` + crafted source).
