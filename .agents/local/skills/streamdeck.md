# Stream Deck Profile JSON

Read & modify Elgato Stream Deck button profiles programmatically.

## Where profiles live

Never hardcode the path — resolve it from the environment:

1. `$STREAMDECK_PROFILES_DIR` (exact dir of `*.sdProfile` bundles), else
2. `$dropbox_sync_dir` + `/streamdeck/symlinked/ProfilesV3`

The `symlinked/ProfilesV3` dir is symlinked from Stream Deck's own app-support
location, so Dropbox is both the sync/backup mechanism *and* the live store.

⚠️ Dropbox may create `manifest (____ conflicted copy ...).json` files
in these dirs — ignore them for edits (they're stale copies) but they're a
symptom of edits racing Dropbox sync; prefer small, quick edit+restart cycles.

## On-disk layout (Stream Deck 4.x / ProfilesV3)

```
<PROFILE_UUID>.sdProfile/
  manifest.json                  # {"Name": "OBS", ...}
  Profiles/
    <PAGE_UUID>/manifest.json  # page or folder with key and dial actions
    <PAGE_UUID>/Images/*.png   # key images
```

Page manifest example

```json
{"Controllers": [{"Type": "Keypad", "Actions": {"<col>,<row>": <action>, ...}}]}
```

- Action keys are `"col,row"` 0-based strings; **missing key = empty slot**.
  On the 32-key XL the first index runs 0-7 (= column) and second 0-3 (= row).
  Confirmed mapping (Wes, base-1 from upper-left of device): JSON `"3,2"`
  renders physically at **row 3 (of 4), column 4 (of 8)** — i.e. human position
  = `(row+1, col+1)` of `(second_index, first_index)`. JSON `"3,2"` sits
  directly left of the Close button at `"4,2"`.
- Each action: `ActionID`, `Name`, `UUID` + `Plugin.UUID` (action type),
  `Settings` (plugin-specific), `States[0].Title` (button label),
  `States[0].Image`.
- Common action UUIDs:
  - `com.elgato.streamdeck.system.open` / `.close` — `Settings.path` = app path
  - `com.elgato.streamdeck.system.hotkey` — `Settings.Hotkeys`
  - `com.corcules.kmlink` (KM Link plugin) — `Settings.param` = payload passed
    to a Keyboard Maestro macro identified by `Settings.uid`; Wes uses it to
    run Hammerspoon Lua (`Settings.label` starts with "Run HS Lua") or fire KM
    macros. Lua strings must avoid `"` (use `'`) because of KM-plugin escaping.

## Python API: `wes.streamdeck`

Lives in `tools/wes_package/wes/streamdeck/` (installed in the dotfiles `.venv`):

```python
from wes.streamdeck import list_profiles, profile, new_action, clone_action

list_profiles()                    # -> [Profile(name, uuid, dir), ...]
profile("Default")                 # by exact name or uuid prefix
prof.find(title="Close")           # also: name=, label=, contains=<json substr>
prof.buttons()                     # iterate every Button on every device layout
b.pos, b.name, b.title, b.label, b.param, b.path, b.uuid, b.settings, b.data
```

The physical device ID lives in the top manifest at `Device.UUID`. The old
`layout.device_uuid` attribute is actually a page ID. Use `layout.page_uuid`.
For repeated profile names specify the device. Always inspect the target page
before writing. The first controller can be an encoder. An empty Actions field
can be null. Keypad and Encoder positions overlap.

```python
from wes.streamdeck import device_names, profile, hotkey, create_profile

plus = profile("Slop Reel", device="4+")
page = plus.current_page
print(plus.app, device_names()[plus.device_id])
for action in page.buttons(controller="Encoder", recursive=True):
    print(action.pos, action.child_path, action.title)

# Inside restarted_stream_deck(), after backing up and checking slots
dial = hotkey("P", left="A", right="D", title="In 10ms")
page.set_button("0,0", dial, controller="Encoder")
page.save()
# page.remove_button("0,0", controller="Encoder") removes only the dial
# create_profile("Other", like=plus, app="/Applications/Other.app")
```

```sh
python -m wes.streamdeck list
python -m wes.streamdeck show 'Slop Reel' --device 4+ --controller Encoder
python -m wes.streamdeck inventory --recursive
python -m wes.streamdeck find Hotkey --device 3XL
```

Slop Reel layouts live in `tools/slop_reel/deck.py`. On Stream Deck 8 close
the editor window and bring the target app forward to test automatic switching.

## ⚠️ Modifying profiles requires a Stream Deck restart

The running app caches profiles in memory and **rewrites these files on quit**,
so JSON edits made while it runs get silently clobbered. Correct order:

1. **Quit** Elgato Stream Deck
2. **Edit** the JSON files
3. **Reopen** Elgato Stream Deck

The module provides this — **agents MUST orchestrate the restart themselves**
(quit → edit → reopen) so Wes doesn't have to do it manually:

```python
from wes.streamdeck import profile, clone_action, restarted_stream_deck

with restarted_stream_deck():          # quits app, yields, reopens app
    layout = profile("Default").current_page
    action = clone_action(layout.find(title="Close")[0], param="<lua or payload>")
    action["States"][0]["Title"] = "Restart\nOBS"
    layout.set_button(free_position, action)   # use a verified empty position
    layout.save()
```

or one-shot: `restart_stream_deck()`.

Dropbox sync of `symlinked/ProfilesV3` is one safety-ish net.
- Before editing a json file, make a copy in a temp directory so you can restore without interrupting Wes.
- If an edit goes south and is unrecoverable, have Wes restore from from dropbox history.

## Example: find a button quickly

```python
from wes.streamdeck import profile
for b in profile("Default").find(contains="obs"):
    print(b.pos, b.name, b.title, b.path)
# 4,2  Close  Close  /Applications/OBS.app
# 5,2  Open   Open   "/Applications/OBS.app"
```
