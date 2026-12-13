# Finder workflow checklist

A working backlog for replacing Finder in daily use, with keyboard workflows first.
This is a compatibility inventory, not a commitment to clone every Finder feature.
Keep the shortcuts we deliberately prefer in Pip Rot.

A checked item means the scoped behavior has an automated check or an explicitly
recorded live result. It does **not** imply complete Finder parity. `Implemented`
means code exists but the listed acceptance check remains open. `Missing` means
no equivalent was identified in this inventory. Record test names or live results
when checking items off; failures stay unchecked.

## Work order

1. Finish clipboard acceptance, especially real Finder exchange and text editors.
2. Reproduce duplicate launch; then test window cycling with known window/process counts.
3. Close selection/navigation gaps that interrupt keyboard file management.
4. Pick further features from actual Finder fallbacks; undo remains deferred.

## Copy, paste, move — current priority

- [x] Cmd+C copies every selected file/folder as file URLs, including spaces,
  quotes, Unicode, and multiple items. `clipboard_test.py`.
- [x] Cmd+V creates copies without removing originals; folders retain nested
  contents. `clipboard_test.py`.
- [x] Option+Cmd+V moves the copied selection, removing original paths only through
  the existing exclusive-move operation. No Cmd+X step. `clipboard_test.py`.
- [x] Paste targets a selected directory; otherwise the selected file's parent,
  or tab root when no current item. `clipboard_test.py` (selected folder, file parent, and root).
- [x] Paste beside a selected file targets its parent. `clipboard_test.py`.
- [x] Clicking blank space below tree rows deselects; Cmd+V and Option+Cmd+V
  then target the tab root despite Qt retaining the previous current folder.
  `clipboard_test.py` reproduces the mouse click and both keyboard shortcuts.
- [x] A destination collision rejects the batch without replacing existing items.
  `clipboard_test.py`, `transfers_test.py`.
- [x] Transfer races cannot overwrite an item created after preflight; self-moves,
  broken-link collisions, and cross-volume moves are guarded. `transfers_test.py`.
- [x] A second clipboard paste while transferring is rejected. `clipboard_test.py`.
- [x] Text-only or mixed local/remote clipboard URLs do not transfer files;
  missing sources report failure. `clipboard_test.py`.
- [x] Address-bar Cmd+C/Cmd+V edit text instead of transferring files.
  `clipboard_test.py`.
- [ ] Verify Cmd+C/Cmd+V in the inline rename editor and directory-notes editor.
- [ ] Live: Finder → Pip Rot copy and move, both single and multiple files/folders.
- [ ] Live: Pip Rot → Finder copy and move, both single and multiple files/folders.
- [ ] Live: Pip Rot → another Pip Rot process, including changing clipboard contents
  before a transfer finishes.
- [ ] Decide whether to update clipboard URLs after a move. Currently the clipboard
  keeps old paths; copying the moved items again is necessary for another transfer.
- [ ] Decide on same-directory paste naming. Current collision rejection is safe;
  Cmd+D already provides automatic duplicate naming.
- [ ] Live: permission errors, disconnected volumes, cloud placeholders, and large
  folder copies keep the UI responsive and report useful failures.
- [ ] Progress/cancellation for long transfers. Missing; do not promise rollback.

## Launch, windows, tabs

- [x] Shell launcher returns promptly, detaches stdio, passes literal arguments,
  and invokes its target once in a controlled test. `launch_test.py`.
- [x] Diagnose duplicate shell-launch windows: one PID opened CLI `.` and then
  received the same cwd as a macOS file-open event. User verified `pip-rot -- .`
  fixes it; wrapper now inserts the separator. `launch_test.py` covers forwarding.
- [ ] Live: recheck plain `pip-rot .` with the updated wrapper and Stream Deck;
  verify one window per launch. Hammerspoon already supplies the separator.
- [ ] Retest Cmd+backtick / Cmd+Shift+backtick across multiple processes and multiple
  windows within one process. Implemented via Hammerspoon; intermittent failure
  reported. Previous success does not close the new report.
- [ ] Verify new-tab, tab switching, close-tab tree focus, and close-window keys.
  Implemented: Cmd+Return, Control+Tab/Shift+Tab, Control+PageUp/PageDown, F8, F9.
- [ ] Verify restart restores expansions/selection for the active tab while cold
  launch does not restore a previous session. Implemented; `restart_test.py`.
- [ ] New window from within the app. Assess need and shortcut (Finder: Cmd+N).
- [x] Side-by-side tabbed panes with focus-scoped actions, keyboard pane switching,
  preserved tabs on unsplit, both-pane transfer refresh, and restart layout.
  `panes_test.py` includes a real cross-pane move and active-context checks.
- [ ] Live: verify the split layout and active-pane cue feel right during course organization.
- [ ] Moving tabs between windows / detaching tabs. Not inventoried as supported.

## Selection, navigation, opening

- [ ] Verify Cmd/Shift multi-selection, Cmd+A, range selection, and keyboard range
  extension across expanded directories. Native Qt selection is not parity proof.
- [ ] Verify typing selects names, Home/End, arrow expansion, parent/sibling node
  movement. Implemented; `parent_shortcut_test.py` covers custom navigation.
- [ ] Verify Cmd+Up parent, Cmd+[ / Cmd+] history, and Go to Folder/path entry.
  Pip Rot uses Cmd+L rather than Finder's Cmd+Shift+G. `history_test.py`, `location_test.py`.
- [x] Open selected files together rather than only the current row.
  `open_selection_test.py` (default-app handoff mocked).
- [ ] Live: several MP4s arrive together in VLC, including selection across directories.
- [ ] Verify single-directory entry and opening multiple selected directories in tabs.
- [ ] Open With app chooser / choosing a nondefault handler. Missing in native UI.
- [ ] Verify Space Quick Look, dismissal, and behavior on multiple selected files.
  Implemented through native Qt for common images, mpv for videos, and qlmanage for remaining formats; `preview_test.py`.
- [x] Avoid the qlmanage movie crash: route videos to mpv; preserve Space toggle
  and selection replacement; close matching previews after successful Trash.
  `preview_test.py`, `trash_test.py`; real generated-video decode passed headlessly.
- [x] While preview is open, arrow-key selection switches its content; rapid
  navigation settles before switching, and Space stops following. `preview_test.py`.
- [x] Native image popup reuses its window without taking tree focus; closing,
  reopening, invalid images, and helper/image transitions covered by `preview_test.py`.
- [ ] Live: verify mpv preview stays above Pip Rot without taking keyboard focus
  during repeated preview/Trash navigation.
- [ ] Verify hidden-file toggle and sorting; persistence of column layout is separate.
- [ ] Sidebar favorites, mounted volumes, and common-folder shortcuts. Assess need.

## Create, rename, duplicate, trash

- [ ] Verify Return / Cmd+R inline rename, Escape cancel, extension selection, and
  failure without overwrite. Implemented; `rename_test.py`.
- [ ] Verify new folder inside, new folder with selection, and nested path creation.
  Implemented; `new_folder_test.py`, `gather_test.py`, `inline_path_test.py`.
- [ ] Verify Cmd+D single-item duplicate and ~number naming. Implemented;
  `duplicate_test.py`. Multi-item duplicate remains a separate gap.
- [ ] Verify Cmd+Backspace only affects an explicit selection and Finder Put Back
  works. Implemented with pinned Homebrew trash; `trash_test.py` mocks the handoff.
- [ ] Undo file operations (Cmd+Z). Deferred; see [TODO.md](TODO.md).
- [ ] Batch rename. Missing; choose preview/safety behavior before implementation.

## Drag and drop / system integration

- [ ] Recheck drag-out into an app and into a Save As dialog. Previously reported
  working by the user; keep a fresh live result when revisiting integration.
- [ ] Verify internal move, Option-drag copy, external drop copy, and refresh retaining
  expanded nodes. Implemented; `drag_test.py`, `transfers_test.py`, `refresh_test.py`.
- [ ] Native Get Info, permissions, size summaries, and metadata inspection. Assess
  native handoff versus an in-app inspector; history diagnostics are not Get Info.
- [ ] Compress/extract archives, Make Alias/Show Original, Share, Tags, and Eject.
  Missing from native Pip Rot actions; prioritize only when needed.
- [ ] Finder comments, Spotlight/Smart Folders, network browsing, iCloud controls,
  icon/gallery/column views, preview pane, and Finder extensions. No parity claim.
- [ ] System-wide default folder handler. Previous macOS registration attempt failed;
  launcher integration is the current supported route. Do not change defaults here.

## Menu audit follow-ups

See [the live Finder menu inventory](FINDER_MENU_AUDIT.md) for coverage and
selection-dependent differences. These are backlog items, not verified Pip Rot
features or an instruction to implement everything at once.

### Keyboard file workflows first

- [ ] Enable/disable and label actions based on selection, clipboard, and focused
  editor. Add Copy Files, Paste Files, and Move Files Here to the right-click menu
  where appropriate; currently they live in Edit and keyboard shortcuts.
- [ ] Deselect All (Finder's Option+Cmd+A) and explicit Select All menu action;
  verify native keyboard range selection too.
- [ ] Offer Finder's Option+Cmd+C pathname shortcut alongside our Cmd+Shift+C.
  Define no-selection/current-directory behavior and keep file URLs distinct from text.
- [ ] Show Clipboard / clipboard inspector: display whether it contains file URLs,
  text, or something else, and which items would paste. Related to the Clippy
  discussion; a separate clipboard manager integration has not been identified.
- [ ] Open With for the entire selection, especially MP4s → VLC, without changing
  defaults. Keep Always Open With as a separate, explicit settings action if added.
- [ ] Get Info (Cmd+I), selection-following Inspector, and multi-item summary info:
  choose native handoff or an in-app implementation; include sizes and permissions.
- [ ] Multi-item Cmd+D duplicate with safe per-item naming; retain our ~number style.
- [ ] Batch Rename with preview and collision rejection; existing inline rename stays.
- [ ] Add native menu equivalents for new window and Close All; keep our preferred
  F8/F9 and tab shortcuts. Test menu state with one versus several tabs/windows.

### Useful next candidates

- [ ] Compress selected items, with a useful archive name and visible result;
  inspect archive extraction and package contents as related workflows.
- [ ] Make Alias / Show Original; distinguish Finder aliases from Unix symlinks.
- [ ] Quick Look multiple selections and slideshow navigation; selecting another
  file while previewing should have a documented outcome.
- [ ] Find by Name / full search scope: define how existing fuzzy pickers cover
  this and what remains (content search, saved queries/Smart Folders).
- [ ] Favorite destinations / Add to Sidebar equivalent, common-folder shortcuts,
  recent directories, and enclosing folder in another window/tab.
- [ ] View Options: column visibility/order/width persistence, sort direction,
  Date Created / Date Added / last-opened metadata, folders grouping, and recursion
  boundaries. Inventory existing Qt abilities before adding a settings surface.
- [ ] Path breadcrumbs and status summary (selected count/size/free space);
  independently toggleable sidebar, preview, toolbar, and status bar if useful.
- [ ] Window menu: list and activate Pip Rot windows across processes, Bring All
  to Front, tab overview, detach tab, merge windows, and progress window.
- [ ] Expose relevant Services / Quick Actions, or documented equivalents through
  our action picker. Existing terminal actions cover part of this already.
- [ ] About/help/keymap discoverability and settings entry points; keep shortcuts
  shown on the actual menu controls.

### Lower priority / explicit product decisions

- [ ] Tags/color labels and Customize Folder; evaluate against `.rotten.md` rather
  than assuming Finder metadata must become our storage format.
- [ ] Share, managed cloud sharing, Copy as Link, AirDrop, Connect to Server,
  volumes/Eject, and offline/download state: assess on real use cases.
- [ ] Duplicate Exactly / Paste Exactly: investigate Finder semantics before
  deciding whether metadata/permissions behavior needs a separate action.
- [ ] Print and Add to Dock: native handoff may be enough; no current commitment.
- [ ] Icon/grid/gallery/column views, desktop icon cleanup, and OS window tiling:
  assess need; our tree and macOS window controls may already suffice.
- [ ] Empty Trash / Delete Immediately: inventoried, intentionally excluded from
  current implementation work; recoverable Trash remains our default.
- [ ] Undo/Redo stays deferred in TODO; keep Put Back available through Finder.
- [ ] Writing Tools, AutoFill, Dictation, Emoji: assess native text-editor support
  separately from file actions; no custom implementation planned.

## Deliberate differences

- No folder merges or silent replacement. A future merge workflow needs a diff preview.
- No destructive Cmd+X file cut; copy first, then choose copy or move at paste time.
- Cross-volume moves hand off to Finder instead of an implicit copy/delete sequence.
- Directory notes use `.rotten.md`, with explicit editing; duration, fuzzy pickers,
  terminal actions, comparison, and nested path creation extend the Finder baseline.
- Keep our preferred tab/window shortcuts; compatibility does not require rebinding them.

## Verification procedure

Work on one unchecked item at a time: write the expected result, reproduce with
throwaway files, add a colocated regression test when practical, implement a narrow
change, and check it off with evidence. For native app integration, an offscreen Qt
test is insufficient: record a live result separately. Never use course footage as
transfer-test fixtures. Preserve the user's clipboard during live interoperability tests.

Focused automated checks, from the repo root:

```sh
QT_QPA_PLATFORM=offscreen tools/pip-rot/.venv/bin/python tools/pip-rot/clipboard_test.py
QT_QPA_PLATFORM=offscreen tools/pip-rot/.venv/bin/python tools/pip-rot/transfers_test.py
QT_QPA_PLATFORM=offscreen tools/pip-rot/.venv/bin/python tools/pip-rot/open_selection_test.py
QT_QPA_PLATFORM=offscreen tools/pip-rot/.venv/bin/python tools/pip-rot/macos_app_test.py
python3 tools/pip-rot/launch_test.py
```

## Latest verification

2026-12-02: all five focused commands above passed. Added an explicit regression
assertion for pasting beside a selected file. Ruff and `git diff --check` passed.
Native Finder clipboard exchange and the intermittent launch/window reports remain
unchecked; these runs did not exercise the live macOS UI.

Live Finder menu audit: [coverage and observations](FINDER_MENU_AUDIT.md).

## Finder references

Baseline inventory uses Apple's [Mac keyboard shortcuts](https://support.apple.com/en-us/102650),
[Mac tips for Windows switchers](https://support.apple.com/en-us/102323), and
[Mac Basics guide](https://www.apple.com/business/enterprise/docs/resources/Employee_Starter_Guide-Mac_Basics-macOS_Ventura.pdf).
Consult the running Finder when version-specific behavior matters. This checklist
records Pip Rot's behavior separately from Apple's documented shortcuts.
