# Finder menu audit

Inspected live on 2026-12-02, macOS 26.5.2 (25F84), through Finder's accessibility
menus. This is an inventory of commands, not a test that those commands work.
Alternate commands exposed by accessibility are included; not every alternate is
visible at once. Disabled commands were recorded too.

Inspected every top-level Finder app menu (Finder, File, Edit, View, Go, Window,
Help). Rechecked File and Edit with a file and two files selected, and File with a
folder selected. Inspected right-click menus for a file, two files, and a folder.
Used local repository files; the initial Desktop movie selection also exposed
video-specific Open With handlers. Closed the newly opened audit window afterward.
No file operations, sharing, default-handler changes, or Trash actions were invoked.
The clipboard was not populated with files for this audit, so Paste/Move commands
were disabled. The system Apple menu is outside this app-menu inventory.

## Commands observed

This section preserves coverage; implementation priorities are in
[the workflow checklist](FINDER_CHECKLIST.md#menu-audit-follow-ups).

| Menu | Commands / submenu families observed |
| --- | --- |
| Finder | About Finder; Settings; Empty Trash (confirmation and alternate); Services; Hide Finder; Hide Others; Show All |
| File — create/window | New Finder Window; New Folder; New Folder with Selection; New Smart Folder; New Tab; Close Window; Close All |
| File — opening | Open; Open in New Tab; Open and Close Window / Open in New Window and Close; Open With; Always Open With; app choices, Other, and (in some contexts) App Store |
| File — inspect/edit | Get Info; Show Inspector; Get Summary Info; Rename / Rename Items; Compress (two accessibility variants); Duplicate; Duplicate Exactly; Make Alias; Quick Look; Slideshow; Print |
| File — integration | Share; Manage Shared File / Folder; Show Original; Add to Sidebar; Add to Dock; Move to Trash; Delete Immediately; Eject (multiple accessibility variants); color labels / Tags; Customize Folder; Find; Find by Name |
| Edit — file/selection | Undo (operation-specific title); Redo; Cut (disabled for selected files); Copy; Copy as Pathname(s); Copy as Link; Paste; Move Item Here; Paste Exactly; Select All; Deselect All; Show Clipboard |
| Edit — text/system | Writing Tools; AutoFill; Start Dictation; Emoji & Symbols |
| View — layout | Icons; List; Columns; Gallery; Use Groups; Sort By; Clean Up; Clean Up Selection; Clean Up By |
| View — controls | Show Tab Bar; Show All Tabs; Hide Sidebar; Show Preview; Hide Toolbar; Hide Path Bar; Show Status Bar; Customize Toolbar; Show View Options; Show Preview Options; Enter Full Screen |
| Go — navigation | Back; Forward; Enclosing Folder (two accessibility variants); Enclosing Folder in New Window; Select Startup Disk; Recent Folders / Clear Menu; Go to Folder; Connect to Server |
| Go — destinations | Recents; Documents; Desktop; Downloads; Home; Library; Computer; AirDrop; Network; iCloud Drive; Shared; Applications; Utilities; Dropbox (installed integration) |
| Window — placement | Minimize / Minimize All; Zoom / Zoom All; Fill; Center; Move & Resize; Full Screen Tile; Remove Window from Set; Move to another display |
| Window — management | Cycle Through Windows; Show Progress Window; Show Previous / Next Tab; Move Tab to New Window; Merge All Windows; Bring All to Front; Arrange in Front; current window list |
| Help | Mac User Guide; Tips for Your Mac |

### Submenus

- Sort By: Name, Kind, Date Last Opened, Date Added, Date Modified, Date Created,
  Size, Tags. Clean Up By: Name, Kind, Date Modified, Date Created, Size, Tags.
- Labels: none, Red, Orange, Yellow, Green, Blue, Purple, Gray; Tags dialog. Folder
  context exposed Customize Folder instead of the file's Tags dialog button.
- Writing Tools: show tools, Proofread, Rewrite, Friendly, Professional, Concise,
  Summarize, Key Points, List, Table, Compose. AutoFill: Contact, Passwords, Credit Card.
- Move & Resize: left/right/top/bottom halves; all four corners; paired halves;
  left/right/top/bottom with quarters; all quarters; return to previous size.
  Full Screen Tile: left/right of screen.
- Services without selection exposed developer tools (Activity Monitor, Allocations
  & Leaks, File Activity, System Trace) and Services Settings. Selected-item context
  menus exposed installed terminal, Windows, CommandPost, and Hammerspoon services.
  Folder context additionally exposed Folder Actions Setup and Terminal-at-Folder
  actions. These are machine-specific registrations, not Finder core features.
- Quick Actions exposed Customize for the inspected source files/folder. Other file
  types may expose additional actions; image/PDF/media Quick Actions need a separate
  audit. Open With app choices also depend on type and installed applications.

## Selection-dependent observations

| Context | Important differences |
| --- | --- |
| No selected item | New Folder with Selection, Rename, Compress, Duplicate, Copy, and Trash disabled; Get Info and Quick Look remained available for the current directory; Copy as Pathname named that directory |
| One file | File-specific Open With / Always Open With enabled; Rename singular; Compress / Quick Look / Copy use the filename; Cut disabled; Deselect All enabled |
| Two files | New Folder with Selection says 2 Items; Rename becomes batch Rename; Compress, Quick Look, Copy and pathname copy describe the set; context menu adds Get Summary Info |
| One folder | Open in New Tab enabled; Open With disabled; Print disabled; Manage Shared Folder listed but disabled; Customize Folder exposed; folder/terminal services available |

Right-click menus repeat many File/Edit commands. They also expose Quick Actions
and Services. New Folder with Selection appeared in the multi-file context menu.
Copy as Pathname and Duplicate Exactly were exposed as alternates. The app's native
menu enabled state should match the selection and focused editor, regardless of
whether a keyboard shortcut or context menu is used.

## Coverage limits / follow-up contexts

- [ ] Mixed file/folder selection and selections across expanded directory parents.
- [ ] Alias, symlink, app bundle/package (including Show Package Contents), archive.
- [ ] Images, PDFs, and videos for type-specific Quick Actions and preview options.
- [ ] Trash selection for Put Back and deletion-related differences.
- [ ] Mounted/removable/network volumes for Eject, connection and permissions behavior.
- [ ] iCloud/shared files and offline/cloud placeholders for download/share controls.
- [ ] Background context menu, populated file clipboard, and actual modifier-held
  menu appearance (accessibility exposes alternates together).
- [ ] Multi-tab and multi-window states, progress window during a disposable transfer.

Do not check these off based on ordinary-file menu availability. Audit their menus
when the corresponding workflow becomes a priority; keep destructive commands as
inventory entries unless explicitly chosen as product work.
