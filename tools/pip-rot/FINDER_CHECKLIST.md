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
- [ ] Reproduce reported duplicate launch using the real installed bundle, from
  Xonsh and Stream Deck. Count processes **and** windows before/after; record argv,
  startup file-open events, and whether an existing app was running.
- [ ] Retest Cmd+backtick / Cmd+Shift+backtick across multiple processes and multiple
  windows within one process. Implemented via Hammerspoon; intermittent failure
  reported. Previous success does not close the new report.
- [ ] Verify new-tab, tab switching, close-tab tree focus, and close-window keys.
  Implemented: Cmd+Return, Control+Tab/Shift+Tab, Control+PageUp/PageDown, F8, F9.
- [ ] Verify restart restores expansions/selection for the active tab while cold
  launch does not restore a previous session. Implemented; `restart_test.py`.
- [ ] New window from within the app. Assess need and shortcut (Finder: Cmd+N).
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
  Implemented through qlmanage; `preview_test.py`.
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

## Finder references

Baseline inventory uses Apple's [Mac keyboard shortcuts](https://support.apple.com/en-us/102650),
[Mac tips for Windows switchers](https://support.apple.com/en-us/102323), and
[Mac Basics guide](https://www.apple.com/business/enterprise/docs/resources/Employee_Starter_Guide-Mac_Basics-macOS_Ventura.pdf).
Consult the running Finder when version-specific behavior matters. This checklist
records Pip Rot's behavior separately from Apple's documented shortcuts.
