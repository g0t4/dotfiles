# wes_package

## wes.clippy

Cross-platform clipboard text (`copy`/`paste`). **Prefer this over shelling
out to `xclip`/`xsel`/etc.** — it mirrors the pbcopy/pbpaste shims from
`.config/xonsh/rc.d/pbcopy-specific.xsh`: native `pbcopy`/`pbpaste` on
macOS, OSC 52 via `osc` when `SSH_CLIENT` is set, then Wayland/X11 tools.

```python
from wes.clippy import copy, paste
copy("hello")
paste()  # "hello"
```

CLI: `clippy "text"`, `echo text | clippy`, or `clippy --paste`.

Over plain SSH (no tty) the OSC 52 copy direction cannot work — run
interactively (`ssh -t ...`) for that; paste queries aren't answered by
most terminals anyway.

## wes.ai

Reusable AI modules to streamline new AI tools with a consistent feel.

TODO:
- create/move shared tracing logic here
- llama-server client creation ChatLlamaServer so we configure timings the same way every time
- message bubble builder

## wes.printing

Basically customizations to `rich.print` (i.e. combine with my `wes.syntax` theme)

## terminal-to-web

Pipe ANSI-colored output into a self-contained HTML page. Force color on
the producer if it normally drops color when stdout is a pipe.

```sh
wes-diff --side-by-side --width 125 --color always before.py after.py | terminal-to-web --open
git log --color=always --oneline -10 | terminal-to-web > history.html
git diff --color=always | terminal-to-web --fragment > changes.html
```

`--open` prints the temporary file path to stderr and leaves the file in the
system temporary directory. The output is a static snapshot. It preserves
spacing and text colors and ignores terminal hyperlinks and cursor movement.

## wes.spotlight

Draw a colored frame (and optional label) around a region of the screen — handy for
"click here" style attention drawing when explaining an app. Two engines: `hs`
(Hammerspoon `hs.canvas` over `hs -c`, no resident process) and `py` (detached
PyObjC overlay that lives for `seconds` or until `clear()`). `auto` prefers `hs`.

```sh
spotlight 1 1013 955 48 --label "click here" --seconds 20
spotlight --clear
```

```python
from wes.spotlight import spotlight, clear

used_engine = spotlight((1, 1013, 955, 48), seconds=20, label="click here")
clear()
```

## wes.treeify

Convert a flat list of paths into a tree view. The core library (`wes.treeify`)
builds trees from any iterable of path strings and renders them with unicode
(pretty, default) or ASCII branch characters.

```sh
fd . . | treeify              # pretty (default)
fd . . | treeify --ascii      # ascii branches
fd -0 . . | treeify --null    # NUL-separated input
fd . . | treeify --icons      # Nerd Font icons per filetype
```

```python
from wes.treeify import treeify_paths, build_tree, render_tree

output = treeify_paths(["./a.txt", "./b.txt", "./subdir/c.txt"])
roots = build_tree(["./a.txt", "./subdir/c.txt"])
plain = render_tree(roots[0], ascii_mode=True)
```

## wes.tree

Combine `fd` + `treeify` into a single `tree` command. It is a thin wrapper
that runs `fd` and pipes its output through `treeify`. Its positional arguments
are **paths**, like GNU `tree`; `fd`'s "the first positional is a pattern"
quirk is opt-in via `fd`'s pattern-mode flags (`--regex`, `-g`/`--glob`,
`-F`/`--fixed-strings`, `--exact`), which hand argument order back to `fd`
untouched. Everything except `--ascii` and `--icons` is passed straight to `fd`.

```sh
tree                            # the current directory
tree ~/.local                   # that directory (`fd . ~/.local` underneath)
tree ~/project ~/other          # several directories at once
tree --max-depth 2 src          # src, two levels deep
tree -H --exclude node_modules ~/project
tree -g '*.py' src              # glob search for python files under src
tree --regex txt ~/project      # regex search 'txt' rooted at ~/project
tree --ascii .                  # ascii branch characters
tree --icons                    # Nerd Font icons per filetype
tree -0 . | other               # NUL-separated output
```

Every positional must name an existing directory. Something that is not one is
an error carrying a hint, so the old `fd` habit fails loudly instead of
silently searching:

```sh
$ tree txt
tree: 'txt' is not a directory; to search entry names use tree --regex txt
```

`--exec`/`--exec-batch` and `--search-path` are passed through untouched: `fd`
redefines what its positionals mean there, so `tree` does not interpret them.

When writing to a terminal, `tree` adds `--color always` to `fd` so file
names stay colored; pass `--color never` (or any `--color` value) to choose
otherwise. `--icons` prepends a Nerd Font icon to each entry based on its
type (folders, or by file extension).

## wes.syntax

Reusuable python modules

Install the command globally from this directory. The editable install keeps
palette and source changes live:

```sh
cd tools/wes_package
uv tool install --editable .
```

`highlight` is the explicit renderer. Run it from any directory:

```sh
highlight
highlight --swatches
highlight --renderer rich --line-numbers
highlight ~/.config/xonsh/apps/hex.py
highlight --language lua
cat path/to/source.py | highlight - -l python
highlight --force-color | less -R
```

Edit `wes/syntax/palette.yaml`, then rerun the same specimen. Put named palettes
under `themes` and set the top-level `default_theme` to the name you want to use.
With the setting omitted, the loader uses the theme named `default`.
Preview any theme with `highlight -l md --theme NAME`.
Each named palette supplies all color roles. Quote hex values such as `'#82b0df'` so
YAML can distinguish them from comments.
`--palette PATH` accepts a YAML file or an existing JSON variant. No terminal preferences are changed. Output uses truecolor
foreground escapes. Six-digit RGB codes in YAML, Python, Lua, and Xonsh strings
and comments, and in CSS color values and comments, get the same background
swatches in Neovim and in the terminal.
Redirected output is plain unless `--force-color` is supplied.
`NO_COLOR` is respected unless forced.

The starting palette aims for visible comments, clear structure, and restrained
punctuation, without bold or italics. Docstrings use the comment color. Definitions
are blue, keywords violet, strings green, numbers orange, classes/exceptions amber,
and builtins/decorators teal. Ordinary names use the terminal's neutral foreground.

Accepted baseline: subtle pastels with distinct hues, especially the rich purple
keywords (`#b394e3`); no bold; neutral ordinary names with red reserved for errors;
matching semantic roles across Python and Lua; amber escapes stand apart from green
string text. Preserve these choices when integrating into daily tools.

Background reference: `#1f2229`, foreground `#cecece`, from the dark variant of your
iTerm2 `Recording 1080p` profile in local and synced preferences. The same background
is configured in `.config/nvim/lua/plugins/colors.lua`. iTerm stores these as Display
P3 components; the hex values here reuse their numeric components as sRGB, so swatch
contrast is an approximation of the terminal appearance. Neither renderer paints
that reference background.

Pygments is lexical: it colors function definitions but does not resolve every
function call or distinguish every type annotation from an ordinary name. Use
`--tokens` to see exactly what it recognized before changing a color mapping.
The optional Rich renderer consumes the same custom Pygments style.

### Tree-sitter highlighting

```sh
highlight tools/wes_package/examples/sample.py
highlight tools/wes_package/examples/sample.lua
highlight --list-languages
highlight --diagnostics -l lua
highlight --pygments tools/wes_package/examples/sample.lua
```

Terminal coloring and capture inspection use headless Neovim. It detects the
filetype and uses the same runtime highlight queries and Wes capture mappings
as the editor, including injected languages such as Markdown code fences.
Put custom rules in `.config/nvim/queries/<language>/highlights.scm` and start
with `; extends` to add them to the installed queries.
Use `--list-languages` to list installed parsers, their query files, and any
load errors. `--diagnostics FILE` shows the exact queries used for that file,
including injections. `--tokens` shows the winning capture and foreground on
each span. Reports use YAML and get syntax colors on a terminal. Rendering
uses syntax captures from a scratch buffer without LSP tokens.

If Neovim cannot detect the language or load its parser and queries, `highlight`
prints Pygments colors when a lexer is available, or plain text otherwise. It
reports the failure on stderr and exits with status 2. `--pygments` selects
Pygments explicitly. Palette explorer views and explicit `--renderer` choices
also use Pygments.

Successful Neovim results are cached under `$XDG_CACHE_HOME/wes/highlight-v1`
(`~/.cache/wes/highlight-v1` by default). Repeated input can reuse the
highlight ranges without starting Neovim. Source text, the palette, and
changes to tracked Neovim configuration, query files, and parsers invalidate
cached results. Use `highlight --refresh-cache FILE` to recompute the entry
immediately, including after changes to external inputs your config reads.

### Syntax highlighting review checklist

The December 2026 inventory counted files visible to `fd --type file --hidden`
that are also tracked in Git. The wider scan covered 165 local checkouts.
Hex-code counts use six-digit RGB candidates at token boundaries, including
fixtures and theme assets. Check an actual capture with `:InspectTree`, then
compare the same specimen in Neovim and `highlight`.

| File type | Files in dotfiles | Files in ask-openai.nvim | Files with hex codes across checkouts |
| --- | ---: | ---: | ---: |
| Markdown | 53 | 90 | 5 |
| JSON / JSONC / JSON5 | 17 | 29 | 131 |
| Xonsh | 32 | 3 | 1 |
| CSS and related formats | 0 | 1 | 48 |
| HTML | 1 | 4 | 27 |
| Fish | 121 | 27 | 2 |
| Zsh | 44 | 0 | 2 |
| Bash / sh | 25 | 3 | 0 |

- [x] YAML, Python, and Lua RGB swatches in strings and comments.
- [ ] Markdown. Review prose and inline code, then verify that fences can
  render swatches using the injected language's query.
- [ ] JSON. Try the theme reference files in `.config/vim/ref`. Check JSONL
  separately because Neovim detects it as a distinct filetype.
- [x] Xonsh RGB swatches in comments and strings, including quoted subprocess
  arguments. See `.config/xonsh/rc.d/voice-intent.xsh`.
- [x] CSS RGB swatches in color values and comments.
- [ ] HTML. Test CSS embedded in HTML. SVG is another candidate for a later
  review.
- [ ] TOML and unified diffs. Check TOML strings and comments, and keep
  addition and deletion colors visible around any swatch in a diff.
- [x] Build a unified diff viewer and capture real cases in [wes.diff](#wesdiff).
- [ ] Review the existing Lua diff code with real edits and test which hunk
  boundaries and line alignments make common changes easiest to read in editor
  and AI workflows. Add emphasis for changes within a line.
- [ ] Fish, Zsh, and Bash/sh. Reuse the string and comment approach after
  the Xonsh pass.

To find more real specimens, run this from any repo:

```sh
rg --hidden --glob '!.git' --count-matches --pcre2 \
   '(?<![A-Za-z0-9_])#[0-9A-Fa-f]{6}(?![A-Za-z0-9_])' .
```

For the local repo collection, run the same search from each checkout:

```sh
for repo in ~/repos/github/g0t4/* ~/repos/wes-config/wes-bootstrap ~/repos/bitbucket/weshigbee/*; do
    [ -e "$repo/.git" ] || continue
    rg --hidden --glob '!.git' --with-filename --count-matches --pcre2 \
       '(?<![A-Za-z0-9_])#[0-9A-Fa-f]{6}(?![A-Za-z0-9_])' "$repo"
done
```

`rg` honors ignore files. This quick search also includes untracked files it
can see. The inventory above counted only tracked files.

### Python API

```python
from rich.console import Console
from wes.syntax.highlighting import highlight_source
from wes.syntax.neovim_highlight import NeovimSession

with NeovimSession() as session:
    source = highlight_source("print('hello')", "python", session=session)
    Console().print(source.rich())
```

Omit the session for one-off calls. Reuse it for multiple snippets. Use
`source.ansi()` for terminal output and `source.backend` to see which backend
handled the snippet.
One-off calls use the span cache by default. Pass `cache_spans=True` to
`NeovimSession` to opt in for a batch. Use `refresh_cache=True` to replace
cached spans. Start a new session to pick up edits to already-loaded queries.

### Wes colors in Neovim

The dotfiles config loads `wes` at startup. Its editor colors and Tree-sitter
foregrounds use the theme selected by `default_theme` in `palette.yaml`.
Neovim reads the palette with the installed Tree-sitter YAML parser. It finds
the palette through `$WES_DOTFILES` or relative to the config file.
Run `:colorscheme wes` to reload the palette after editing it.

Try the existing specimens side by side from the dotfiles root.

```sh
nvim -O tools/wes_package/examples/sample.{lua,py}
```

Use `:Inspect` on a token to see its Tree-sitter captures. Tree-sitter
and Pygments recognize different tokens, so some spans can differ.

#### Where the Lua queries come from

Neovim ships a base query at `$VIMRUNTIME/queries/lua/highlights.scm`. On
Nix, `$VIMRUNTIME` lives under `/nix/store` and its path changes with the
build. The dotfiles setup uses these Lua query files:

- `~/.local/share/nvim/site/queries/lua/highlights.scm` is the installed base query.
- `~/.config/nvim/queries/lua/highlights.scm` extends it with dotfiles captures.

List the files used by the current session. Use `"python"` in place of
`"lua"` to inspect Python's queries.

```vim
:lua vim.print(vim.treesitter.query.get_files("lua", "highlights"))
```

The queries decide which syntax nodes get a capture, such as
`@keyword.return`. The [Wes highlight mappings](../../.config/nvim/lua/non-plugins/wes_syntax_colors.lua)
assigns the matching Lua highlight group `@keyword.return.lua` the YAML
palette's `keyword` color.

For the first tuning pass, compare comment readability, keyword saturation,
string brightness, and punctuation contrast. Change one role at a time against
the same sample, then verify it on a real file.

## Daily use in Xonsh

Interactive `cat` runs `highlight` for regular files and uses plain `cat` for
pipes and redirects. Use `command cat` for raw output at the prompt. Image
previews and directory listings are also available.

```xonsh
cat tools/wes_package/examples/sample.py
cat tools/wes_package/examples/sample.lua
cat bash/.bashrc
echo 'print("hello\\n")' | highlight - -l py
```

Python source previews in abbreviation help and Fish-wrapper help use this
same palette through Rich. Palette edits apply to the next invocation.

Bash and `sh` views color external command words (for example `git` and `jq`)
blue at command positions, while flags and other plain arguments remain neutral.
This also applies to `run_bash` commands in the Python chat viewer through the
shared `wes.syntax` renderer. The distinction is lexical; it does not check
whether a command is installed or execute the source.

## Markdown and grayscale experiments

Markdown source (`.md`, `.markdown`, `-l md`, `-l markdown`) now uses the same
palette: purple headings, teal inline code/quotes, amber emphasis, blue link
labels, and slate URLs. Language-tagged triple-backtick fences use the same
lexer selection as standalone source, including the custom Bash and Xonsh lexers.
Markdown punctuation stays visible. Use `highlight --pad-tables README.md` to
align pipe tables and draw box borders in the output. Wide tables wrap to the terminal width in
interactive use. Pass `--width 80` to choose a limit, including when piping.
Tables keep their natural width when the limit cannot fit the borders and
minimum column widths. The flag leaves the file and fenced examples intact. No bold
or italic font styles are applied. Interactive `cat file.md` no longer implicitly
pipes through glow; use `glow file.md` explicitly for its rendered view.

```sh
highlight -l md
highlight -l md --grayscale
highlight --grayscale
highlight --grayscale --swatches
```

`--grayscale` is derived from the current palette on every invocation. It removes
chroma while preserving linear sRGB relative luminance (within 8-bit rounding),
which keeps the brightness hierarchy and approximate contrast rather than using
a simple RGB average or HSL lightness. The color theme remains the default.
The terminal background is always preserved, even for grayscale; the grayscale
swatch report uses a converted background reference for its contrast calculation.

## Palette explorer

Every view accepts the same file argument (or `- -l python` for stdin). With no
file, it uses the built-in sample for the selected language. Sweeps repeat the
same text in each cell and never change your saved palette or terminal settings.

```sh
# Real files work as the sample for every sweep.
highlight path/to/project.py --sweep background
highlight path/to/project.py --sweep background-tint
highlight path/to/project.py --sweep vision
highlight path/to/project.py --sweep hue-shuffle --seed 42

# Zoom out, then rerun to fit more cells; or force a column count.
highlight -l md --sweep background --sample-lines 18 --columns 3

# Actual raster blur, shown inline in iTerm2.
highlight path/to/project.py --blur
highlight path/to/project.py --sweep blur --steps 5 --blur 3 --output /tmp/blur.png

# One-off transforms and combinations.
highlight path/to/project.py --vision deutan --severity 75
highlight path/to/project.py --hue-shuffle --seed 42
highlight path/to/project.py --sweep background --grayscale
highlight path/to/project.py --sweep background --blur 2 --output /tmp/backgrounds.png

# Keep variants so you can retry a favorite by number.
highlight path/to/project.py --sweep hue-shuffle --seed 42 --export-dir /tmp/themes
highlight path/to/project.py --palette /tmp/themes/03.json
```

The grid defaults to `terminal columns / (longest sample line + divider)` with a
minimum cell width of 32. Labels also count toward cell width. Zooming out changes
the terminal's reported column count; rerun to recompute the layout. `--columns`
overrides it. Very long lines or too many forced columns can be cropped by the
terminal; use fewer columns, zoom out, or export an image with `--output`.
Full file contents are used by default; `--sample-lines N` selects its first N
lines. Tabs expand to four spaces. Trailing blank lines are trimmed for the grid.

Background selection starts with **fixed foreground colors**. `background`
sweeps OKLab lightness around your existing background, keeping its hue/chroma
when they fit in sRGB. Default: seven variants spanning 0.21 in lightness;
`--bg-span` adjusts that range and `--steps` sets the count. Odd counts contain
the exact original background. First choose the brightness neighborhood where
prose feels comfortable and comments stay readable. Then `background-tint`
compares the current background, a neutral gray, and five gentle tints at that
same lightness. It has seven fixed variants. Try short samples, then long files.
Explorer cells paint their background explicitly; ordinary highlighting still
preserves your terminal background. No terminal preferences are written.

`vision` compares the original with protan (red discrimination), deutan (green),
and tritan (blue/yellow) simulations. `--vision` selects one; `--severity` ranges
from 0 to 100. These use the Machado et al. model through
[Colorspacious](https://colorspacious.readthedocs.io/en/latest/reference.html#simulation-of-color-vision-deficiency)
on linear sRGB, including the background, with output clipped to sRGB gamut.
They are contrast experiments, not a literal prediction of an individual's vision;
intermediate tritan severities are particularly approximate.

Hue shuffles permute the distinct accent hues in OKLCH, preserving each role's
lightness and chroma where possible. Out-of-gamut colors reduce chroma while
keeping lightness/hue. Neutral text/comments/punctuation and background stay
fixed; roles sharing an original accent remain grouped. `--seed` makes shuffles
reproducible. A sweep includes the original plus `--steps - 1` consecutive seeds.

`--blur [radius]` uses Pillow Gaussian blur on a rendered text image (default
2 pixels at `--font-size 16`). A blur sweep runs from sharp to the selected radius,
or 3 pixels by default. Labels stay sharp. Images use a regular monospace font,
with no bold or italics; `--font` supplies a different TTF/TTC and `--font-size`
sets its size. This is a controlled specimen, not a screenshot of your terminal.
PNG output defaults to `/tmp/wes_package-blur.png`; `--output` chooses a path and
can export any sweep. iTerm2 gets an inline preview using its image protocol,
with explicit width in terminal cells rather than native pixels. This accounts
for zoom and Retina scaling; the raster grid's padding counts toward the width,
and oversized grids shrink to fit the pane while preserving aspect ratio. Saved
PNGs keep their original pixel dimensions. Other terminals can open the PNG in
an image viewer.

Sweep builders live in `explorer.py`'s `SWEEPS` registry and return labeled
`Variant` objects. Terminal layout, image rendering, composition, and palette
exports are shared, so new sweep techniques can use the same machinery. Exports
contain numbered palette JSON files and a manifest with labels and blur radii.

## Xonsh

Xonsh source uses Xonsh's own Pygments plugin (`xonsh.pyghooks.XonshLexer`)
with our palette and a small `SourceXonshLexer` subclass. It ends import states
at ordinary newlines so following Python statements aren't mistaken for module
names; explicit backslash continuations remain supported. `.xsh`, filenames ending in `xonshrc`, and `-l xsh`/`xonsh`
route through it in `highlight`. It also works in sweeps
and Markdown fences labeled `xonsh` or `xsh`.

```xonsh
cat .config/xonsh/rc.d/learn.xsh
```

```sh
highlight -l xonsh
highlight .config/xonsh/rc.d/learn.xsh --sweep background
```

Explicit subprocess constructs such as `$(cat foo.py)` and `$[cat ./foo.py]`
enter shell mode in the native lexer. Bare commands in whole-file highlighting
have limitations and may be classified as Python names; recognition can also
depend on the environment. Relative/absolute paths are included in the specimen
to make these cases visible as we iterate. Highlighting does not execute source.

## Using the library in another Python tool

Install the local package into that tool's environment, preferably editable:

```sh
uv pip install --python /path/to/tool/.venv/bin/python -e "$WES_DOTFILES/tools/wes_package"
```

Or declare it in the tool's `pyproject.toml` (as the chat viewer does):

```toml
[project]
dependencies = ["wes_package"] # alongside the tool's existing dependencies

[tool.uv.sources]
wes_package = { path = "../dotfiles/tools/wes_package", editable = true }
```

```python
from rich.console import Console
from wes.syntax import syntax

Console().print(syntax(markdown_text, "markdown", word_wrap=True))
Console().print(syntax(python_source, "python", grayscale=True))
```

`syntax()` returns a Rich `Syntax` renderable, usable inside panels/groups/trees.
It preserves the terminal background and forwards Rich options such as
`word_wrap` and `line_numbers`. `load_style()`, `make_style()`,
`style_for_lexer()`, `source_lexer()`, and `grayscale_color()` are available for lower-level uses.
`palette=` accepts a YAML or JSON path, and `theme=` selects a named palette.
The CLI and library use the same packaged `wes/syntax/palette.yaml` by default.
Editable installs read palette edits on
each new renderable. Library calls do not invoke the explorer or image renderer.

Neovim and `highlight` use the repository's `queries/diff/highlights.scm`
for unified diffs. The palette's `diff_add`, `diff_delete`, `diff_header`,
and `diff_hunk` roles also drive `syntax(patch_text, "diff")` and
`highlight --pygments`. Context lines use the normal text color. Neovim's
side-by-side diff uses `diff_change_bg` for changed lines and `diff_text_bg`
for the changed span within a line.

`syntax(patch_text, "apply-patch")` extends those diff rules for tool patches:
Add File is green, Delete File red, Update File blue, Move to teal, and
Begin/End Patch or End of File markers slate. Hunk bodies retain ordinary diff
colors. This lexer only highlights text; it never applies a patch.

## wes.diff

Run `wes-diff --examples` (`wde` in Xonsh) for copyable workflows and a guide to
Git ranges. `wes-diff --help` (`wdh`) includes the same examples after the options.

`wes-diff` displays unified patches with the Wes diff colors. With no arguments
it shows the current working-tree diff on a terminal and reads the patch when
stdin is piped. Two paths are compared by Git. Choose an algorithm with
`--algorithm myers|minimal|patience|histogram` when generating a comparison.
Use `--staged` for the Git index diff, optionally followed by path filters.
In Xonsh, `gds` expands to `wes-diff -y --staged`. Two-path comparisons exit
with 1 when the paths differ and 2 on errors.

```sh
wes-diff
wes-diff -y --staged
git diff --no-color --cached | wes-diff
wes-diff changes.patch
wes-diff --algorithm histogram before.lua after.lua
wes-diff --replay markdown-table-column
wes-diff -y --replay indent-extract
```

Use `--syntax` for source colors in unified or side-by-side output. The
`wes.syntax` Pygments lexer reads each side of a hunk separately, using its
filename. Syntax outside the hunk (for example, the start of a multiline
string) may be missing. Unknown extensions keep the normal diff colors.
The signs or numbered gutters indicate additions and deletions. The
background marks changed words.

In normal terminal output, `--syntax` enables `--changed-bg`, `--dim-context`
and `--dim-unchanged`. Turn off individual layers with their `--no-` forms.
An explicit `--line-bg` replaces the implicit `--changed-bg`. Without
`--syntax` all contrast options remain opt-in.
`--line-bg` adds a red or green tint beneath changed lines and keeps the
stronger word background. Standalone additions use the same teal as the
standard word highlight (`diff_text_bg`). Standalone deletions use
`diff_delete_bg` from the same palette. `--changed-bg` tints standalone additions and
deletions the same way but limits the tint to changed words on paired edits.
It takes precedence over `--line-bg` and falls back to whole lines with
`--no-word-diff`. `--dim-context` asks the terminal to dim unchanged
lines. `--dim-unchanged` dims the unchanged parts of a paired edit, leaving
changed words bright. It leaves standalone insertions and deletions alone
and has no effect with `--no-word-diff`. `--dim-changed` dims changed words and standalone edits,
keeping shared code bright even with `--syntax` unless you explicitly dim it.
With `--no-word-diff`, it dims the entire edited line. All five work with or without
`--syntax` in unified and side-by-side views.

```sh
wes-diff -y --syntax --ref HEAD
wes-diff -y --syntax --line-bg --ref HEAD
wes-diff -y --syntax --no-dim-context --ref HEAD
wes-diff -y --dim-changed before.py after.py
wes-diff -y --syntax --no-changed-bg --no-dim-context --no-dim-unchanged --ref HEAD
```

If a language is missing, check the filename mapping in `wes.syntax` first.
A future `--language` override could handle inputs without a useful filename.

### Compare display options in the playground

```sh
wes-diff --playground --syntax --replay line-contrast
wes-diff --playground --syntax --ref HEAD --variant=--line-bg
wes-diff --playground --syntax --replay line-contrast --variant=--line-bg --variant=--changed-bg
wes-diff --playground --syntax --dim-context --replay line-contrast --variant=--dim-unchanged
wes-diff --playground --staged --variant=base --variant='--syntax --dim-context'
git diff --no-color | wes-diff --playground --syntax
```

The playground keeps contrast flags independent of syntax to isolate their
effects. The default grid compares the baseline, line backgrounds, dimmed context,
and both. **↑/↓** or **k/j** scroll all views, **Space/b** page, and **q**
or **Esc** exits. Resizing reflows the same patch. Redirect output for a
static comparison. Color follows the normal `--color` setting.

Shared arguments apply to all panes. One `--variant` adds a comparison to
the base. With two to four, each defines one pane. Use `base` for unchanged
options or quote a list of `--syntax`, `--word-diff`, `--line-bg`, `--changed-bg`,
`--dim-context`, `--dim-unchanged`, `--dim-changed` flags or their `--no-` forms. The playground interprets
only rendering flags. Git inputs and the algorithm stay fixed.

In Xonsh, `diff_two_commands 'printf before' 'printf after' --playground`
captures each command once and compares its output in all panes.

### Export a comparison

```sh
wes-diff -y --syntax before.py after.py
wes-diff --syntax --staged
wes-diff --json --algorithm histogram before.py after.py > comparison.json
git diff --no-color | wes-diff --json --no-syntax
wes-diff --json --ref HEAD~3..HEAD | jq '.patches[].hunks[].aligned[] | select(.kind == "replace")'
```

`--json` writes one versioned document, including for revision ranges.
It keeps the usual exit codes and ignores terminal width and color settings.
Version 1 has `settings`, optional path labels and a `patches` array.
The algorithm reflects the explicit option or Git configuration. It is
`null` for an existing patch. Each patch includes its heading, UTF-8 patch
text (invalid bytes become replacement characters), and parsed hunks.
Metadata-only changes such as binary diffs are retained in the patch text.

- `git_rows` records original patch order with one-based old and new line
  numbers. A missing side is null. Context rows have both numbers.
- `aligned` contains Wes pairs with kind `equal`, `insert`, `delete` or
  `replace`. Each present side has its number, original text, zero-based
  `patch_row`, `no_newline`, `word_spans` and `syntax`.
- Word ranges are `[start, end]` pairs. Syntax ranges carry `start`, `end`,
  token name and RGB hex color. Both use zero-based Unicode code points
  with exclusive ends, before tab expansion. Use `--no-syntax` or
  `--no-word-diff` to skip a layer. Both are included by default in JSON.

### Terminal output

Color defaults to terminal output, and `--color always` also works through a
pager. Redirected unified output preserves the patch bytes. Unified color uses
the same Neovim queries as `highlight` and displays the original patch if those
queries are unavailable.

Use `-y` or `--side-by-side` for numbered, wrapped columns. Git defines the
files and hunks. Within a hunk, Wes pairs lines by text with leading spaces and
tabs removed, then displays the original indentation on both sides. Paired
changed lines get intra-line word and punctuation emphasis. Use
`--no-word-diff` to color whole lines instead. `--width` sets the combined
terminal width. A view narrower than 30 columns falls back to unified.

Each file heading shows the path once for an in-place edit. Renames use the
palette's `diff_rename` color and display Git's similarity score. A rename with
unchanged content shows `100% similar`. The rails use the deletion and addition
colors for changed rows. Plain output shows `-` and `+` before the right-aligned
line numbers, separate from any signs in the code.

In `git tail`, `f` opens the patch with Wes side by side. `i` cycles **Wes →
Delta → icdiff → Wes**, skipping tools that are unavailable. `Tab` switches the
Wes and Delta layouts. `w` toggles word emphasis for the Wes columns.
In a Wes patch, press `e` to emphasize shared code, then `e` again to
emphasize edits at the same scroll position. `E` restores normal contrast.
Try `git tail HEAD`, then press `f` and `e`.

The Xonsh `diff_last_two_commands` family and F6 use the same columns and label
them with the commands being compared.

`W` toggles whole-function context. In the Wes and Delta views, `D` toggles
Git's built-in Python diff driver for the current review session. Repository
attributes take precedence.

In Xonsh, `gap` and `grp` use Wes colors and changed-word emphasis in Git's
unified patch prompt. The display hides hunk ranges and blanks the old path
row when the new path repeats it. Git handles splitting and manual patch edits.

### Capture troublesome patches

```sh
git diff --no-color | wes-diff --capture wrapped-table \
    --tool delta \
    --command 'git diff | delta' \
    --problem 'Adding one column made the whole table look replaced.' \
    --expect 'Make the new column easy to follow down the rows.'

wes-diff --replay wrapped-table
wes-diff --compare-case-viewers indexed-palette-reorder
```

`--compare-case-viewers NAME` stacks Wes, Delta, and icdiff for a single case, with a
rule between viewers. Delta gets the saved patch. icdiff compares the two
excerpts from each saved hunk because a patch can omit parts of the file.
Missing viewers are noted in the output.

### Compare Git revisions

```sh
wes-diff --compare-ref HEAD
wes-diff --compare-ref HEAD~3..HEAD
wes-diff -y --ref main..feature --view commits
wes-diff -y --ref main..feature --view net
```

Use a SHA, branch, tag, or other Git commit ref. `--compare-ref` uses the same
three viewers as `--compare-case-viewers`. `--ref` uses Wes alone, with `-y` for
side by side. Both accept `--algorithm`.

For `A..B`, the commits view shows commits reachable from B but not A, oldest
first in topological order. Each merge commit is compared with its first
parent. The net view compares the snapshots at A and B directly. A range shows
both views by default, with the net diff last.

### Where cases are stored

Each case lives under `${XDG_STATE_HOME:-$HOME/.local/state}/wes/diff/cases`.
It has the original `input.patch` and a `case.yaml` with the tool, command,
problem, and optional expected presentation. The command is saved as text.
You can use `--cases-dir` to point capture or replay at another folder.
In Xonsh, press Tab after `--replay` or `--compare-case-viewers` to browse built-in and
local cases. New captures appear on the next completion. `wd` expands to
`wes-diff -y`.

Copy cases you want to keep as regressions into `wes/diff/cases/` in this
package. The tests replay every case and check that the patch survives rendering
intact. Add a `check` mapping like the starter cases to assert specific diff
colors. Keep the original before and after files when the case is about how an
algorithm chose hunk boundaries or paired lines. A patch may omit needed
context.

### Reindent and extract cases

The catalog includes `indent-few`, `indent-grouped`, and `indent-extract`.
They use the real `rn` function from the Xonsh config. The last two include
50 reindented lines with blank lines between groups. The extraction also
inserts a nested function signature and a call below the body.

On the extraction, Git with the local patience setting emitted **54 additions
and 51 deletions**. Myers produced 57/54 and histogram 58/55. Git `-w`
isolated three additions, including the blank line, but also suppressed the
indentation edits. Delta 0.19.2 paired the old usage message on line 31 with
the new error handler on line 53. icdiff 2.0.10 avoided several such pairings
but split much of the middle into separate deletion and addition rows. Wes
pairs all 50 reindented lines within the same Git hunk and leaves the three
new lines on the right.

```sh
wes-diff --replay indent-extract | delta --side-by-side --line-numbers --paging=never --width=200
wes-diff -y --width 200 --replay indent-extract
wes-diff -y --replay indent-extract-with-edits
```

The last case changes two checks inside the extracted body and adds a log line
next to one of them. When the surrounding lines agree on the indentation
shift, Wes compares the contents of the edited line with its nearby candidates.
The realignments stay within the hunk. Word emphasis shows extra indentation
separately from the changed checks.

### Replay cases from repository history

| Replay | What it exercises |
| --- | --- |
| `python-wrapped-argument` | An 8-line edit wraps an existing argument in `Padding`. The argument still pairs across the indent shift. |
| `lua-guard-dedent` | Two commits split explicitly for review. The combined patch pairs all 20 dedented lines and shows just the two guard lines as removed. |
| `python-moved-guard` | A 106-line patch moves a condition and dedents 51 lines. The body still pairs through nested branches and repeated returns. |
| `generated-abbreviation-offsets` | Regeneration updates dozens of `# Fish line` comments alongside two insertions and one command edit. Current Wes loses the abbreviation alignment. |
| `indexed-palette-reorder` | All 16 colors survive a reorder, but the changed index comments make the moves look like replacements. |
| `message-panel-extraction` | A function moves between files and changes as it is wired back up. The current view shows two separate file diffs. |

The generated abbreviation patch is the first candidate for improving alignment.
The original commit `512e5a68b` calls out the difference between Delta and
icdiff. On the saved patch, Wes pairs old `gdlcu` with new `gdlc_icdiff`, and
Delta 0.19.2 with the local config pairs old `gg` with new `gd_stat`. Running
icdiff 2.0.10 on the two original files pairs `gdlcu` and `gd_stat` with their
counterparts. The Wes test records that expectation as a known failure. The
same issue can arise with generated positions, updated counters, or reformatted
lines that remove the exact anchors across an entire hunk.

From the dotfiles root, compare the combined patch with each original step:

```sh
wes-diff -y --replay lua-guard-dedent
git -C ../ask-openai.nvim show --format= --no-color 58cefc1c6 -- lua/ask-openai/agents/frontend.lua | wes-diff -y
git -C ../ask-openai.nvim show --format= --no-color bd8aa2524 -- lua/ask-openai/agents/frontend.lua | wes-diff -y

wes-diff -y --replay message-panel-extraction
git -C ../ask-openai.nvim show --format= --no-color b41810e89 -- tools/chat_viewer/__main__.py tools/chat_viewer/message_panel.py | wes-diff -y
git -C ../ask-openai.nvim show --format= --no-color e79f27844 -- tools/chat_viewer/__main__.py tools/chat_viewer/message_panel.py | wes-diff -y
```

For another history pass, look for `return early`, `separate commit`, `reorder`,
and `regenerate` alongside diff-tool and refactor terms. Compare the same path
across nearby commits and rank by per-file added plus deleted lines. Look at
balanced delete/add counts separately. They can reveal moves or indentation
shifts even when the subjects just say `cleanup`. In `devtools.nvim`,
`32fec5b` and `3b66b77` form another guard-and-dedent sequence. Its Markdown
separator complaint at `75076d2` is already covered by `markdown-table-column`.

### Existing corpora

- [Delta's side-by-side tests](https://github.com/dandavison/delta/blob/0.19.2/src/features/side_by_side.rs#L551)
  are the base for wrapping, width, and Unicode layout cases.
- [icdiff's golden tests](https://github.com/jeffkaufman/icdiff/blob/master/test.sh)
  cover whitespace highlighting, truncation, line numbers, and multiple
  widths. The `show-spaces` case borrows that whitespace coverage.
- [Difftastic's snapshots](https://github.com/Wilfred/difftastic/blob/master/sample_files/compare.expected)
  exercise side-by-side alignment. The `align-footer` case adapts an example
  with a one-sided block above shared context.
- [Git's diff output tests](https://code.googlesource.com/git/+/466a3a1afdd82bb2b0e24e5cbed1ff3b35c19abd/t/t4013-diff-various.sh)
  cover patch formats and options. Use them for renderer compatibility.
- [The GumTree diff dataset](https://github.com/monperrus/dataset-diff-gumtree)
  has 144 before/after examples with unified, patience, and GumTree output.
  Use it to compare how algorithms present the same edit.
- [Diff-XYZ](https://huggingface.co/datasets/JetBrains-Research/diff-xyz)
  has 1,000 real before/after/diff cases for patch understanding and generation.
  Use it for IDE and AI experiments.
