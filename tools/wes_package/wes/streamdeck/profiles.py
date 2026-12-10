"""Read & modify Elgato Stream Deck profile JSON files.

Profiles live as ``<UUID>.sdProfile`` bundles. On this machine the canonical
copy is *symlinked* into the Dropbox sync dir (so it is backed up & synced).
The location is resolved from the environment -- never hardcode it:

1. ``$STREAMDECK_PROFILES_DIR`` if set (exact dir containing ``*.sdProfile``)
2. ``$dropbox_sync_dir`` + ``/streamdeck/symlinked/ProfilesV3``

Bundle layout (Stream Deck 4.x, "ProfilesV3")::

    <PROFILE_UUID>.sdProfile/
      manifest.json                  # {"Name": "OBS", ...} profile name
      Images/*.png                   # key images
      Profiles/
        <DEVICE_UUID>/manifest.json  # one per physical device this profile
                                     # is assigned to; buttons live here

Device manifest layout::

    {"Controllers": [{"Actions": {"<col>,<row>": <action>, ...}}, ...], ...}

Keys are strings ``"col,row"`` (0-based; first index = column: 0-7 on a
32-key XL, second = row: 0-3). A missing key = empty button slot.
Human-facing position (base-1, upper-left origin) = ``(row+1, col+1)``
of the JSON key, e.g. ``"3,2"`` renders at physical row 3, column 4.
Each action dict looks like::

    {"ActionID": "<uuid>", "Name": "Close", "UUID": "com.elgato.streamdeck.system.close",
     "Plugin": {"Name": ..., "UUID": ..., "Version": ...},
     "Settings": {...},           # plugin-specific (path / label+param / hotkeys)
     "States": [{"Title": "Close", "Image": "Images/....png", ...}],
     ...}

.. warning::
   Stream Deck caches profiles in memory and *rewrites* these files.
   Always :func:`restart_stream_deck` (quit -> edit -> reopen) when modifying;
   see :func:`restarted_stream_deck`. The app must be quit *before* editing,
   otherwise it can clobber your changes when it exits.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import uuid as uuidlib
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

APP_NAME = "Elgato Stream Deck"


class ProfilesDirNotFound(RuntimeError):
    pass


def profiles_dir() -> Path:
    """Resolve the dir containing ``*.sdProfile`` bundles (see module docs)."""
    env = os.environ.get("STREAMDECK_PROFILES_DIR")
    if env:
        p = Path(env).expanduser()
        if not p.is_dir():
            raise ProfilesDirNotFound(f"$STREAMDECK_PROFILES_DIR is not a dir: {p}")
        return p
    dropbox = os.environ.get("dropbox_sync_dir")
    if dropbox:
        p = Path(dropbox).expanduser() / "streamdeck" / "symlinked" / "ProfilesV3"
        if p.is_dir():
            return p
    raise ProfilesDirNotFound(
        "set $STREAMDECK_PROFILES_DIR or $dropbox_sync_dir "
        "(expected <dropbox>/streamdeck/symlinked/ProfilesV3)"
    )


@dataclass
class Button:
    """One Stream Deck key. ``pos`` is the ``"col,row"`` key in Actions."""

    profile: "Profile"
    layout: "DeviceLayout"
    pos: str
    data: dict

    @property
    def title(self) -> str:
        states = self.data.get("States") or [{}]
        return (states[0].get("Title") or "").replace("\n", " ").strip()

    @property
    def name(self) -> str:
        return self.data.get("Name") or ""

    @property
    def uuid(self) -> str:
        return self.data.get("UUID") or ""

    @property
    def settings(self) -> dict:
        return self.data.get("Settings") or {}

    @property
    def label(self) -> str:
        return self.settings.get("label", "")

    @property
    def param(self) -> str:
        return self.settings.get("param", "")

    @property
    def path(self) -> str:
        """App/file path for Open/Close actions."""
        return self.settings.get("path", "")

    def __repr__(self) -> str:
        return f"<Button {self.profile.name} {self.pos} {self.name!r} {self.title!r}>"


@dataclass
class DeviceLayout:
    """One ``Profiles/<DEVICE_UUID>/manifest.json`` = one device's button grid."""

    profile: "Profile"
    device_uuid: str
    manifest_path: Path
    _data: dict = field(repr=False)

    @property
    def controllers(self) -> list[dict]:
        return self._data.get("Controllers") or []

    def buttons(self) -> Iterator[Button]:
        for controller in self.controllers:
            for pos, action in sorted(
                (controller.get("Actions") or {}).items(),
                key=lambda kv: tuple(int(part) for part in kv[0].split(",")),
            ):
                yield Button(profile=self.profile, layout=self, pos=pos, data=action)

    def find(self, *, title: str | None = None, name: str | None = None,
             label: str | None = None, contains: str | None = None) -> list[Button]:
        """Find buttons by title / action name / KM label, or a case-insensitive
        substring of the whole action JSON (``contains``)."""
        found = []
        for btn in self.buttons():
            if title is not None and title.lower() not in btn.title.lower():
                continue
            if name is not None and name.lower() not in btn.name.lower():
                continue
            if label is not None and label.lower() not in btn.label.lower():
                continue
            if contains is not None and contains.lower() not in json.dumps(btn.data).lower():
                continue
            found.append(btn)
        return found

    def set_button(self, pos: str, action: dict) -> None:
        """Add/replace the action at ``pos`` (``"col,row"``)."""
        self.controllers[0].setdefault("Actions", {})[pos] = action

    def remove_button(self, pos: str) -> None:
        self.controllers[0].get("Actions", {}).pop(pos, None)

    def save(self) -> None:
        self.manifest_path.write_text(json.dumps(self._data, indent=2) + "\n")


@dataclass
class Profile:
    """One ``<UUID>.sdProfile`` bundle (a named set of button layouts)."""

    uuid: str
    dir: Path
    name: str
    _top_manifest: dict = field(repr=False)

    @property
    def manifest_path(self) -> Path:
        return self.dir / "manifest.json"

    @property
    def layouts(self) -> list[DeviceLayout]:
        out = []
        profiles_root = self.dir / "Profiles"
        if not profiles_root.is_dir():
            return out
        for device_dir in sorted(profiles_root.iterdir()):
            manifest = device_dir / "manifest.json"
            # skip Dropbox "conflicted copy" manifests
            if device_dir.is_dir() and manifest.is_file():
                out.append(DeviceLayout(
                    profile=self,
                    device_uuid=device_dir.name,
                    manifest_path=manifest,
                    _data=json.loads(manifest.read_text()),
                ))
        return out

    def buttons(self) -> Iterator[Button]:
        for layout in self.layouts:
            yield from layout.buttons()

    def find(self, **kwargs) -> list[Button]:
        """See :meth:`DeviceLayout.find` -- searches every device layout."""
        return [btn for layout in self.layouts for btn in layout.find(**kwargs)]

    def __repr__(self) -> str:
        return f"<Profile {self.name!r} {self.uuid[:8]}>"


def list_profiles() -> list[Profile]:
    """All profiles, sorted by display name."""
    root = profiles_dir()
    out = []
    for bundle in sorted(root.glob("*.sdProfile")):
        manifest = bundle / "manifest.json"
        if not manifest.is_file():
            continue
        top = json.loads(manifest.read_text())
        out.append(Profile(
            uuid=bundle.name[: -len(".sdProfile")],
            dir=bundle,
            name=top.get("Name") or bundle.name,
            _top_manifest=top,
        ))
    return sorted(out, key=lambda p: p.name.lower())


def profile(name_or_uuid: str) -> Profile:
    """Look up one profile by (case-insensitive) name or uuid prefix."""
    needle = name_or_uuid.lower()
    for prof in list_profiles():
        if prof.name.lower() == needle or prof.uuid.lower().startswith(needle):
            return prof
    raise KeyError(f"no profile matching {name_or_uuid!r}")


def new_action(
    plugin_uuid: str,
    *,
    name: str = "",
    plugin_name: str = "",
    plugin_version: str = "1.0",
    title: str = "",
    image: str = "",
    settings: dict | None = None,
) -> dict:
    """Build a fresh action dict with the keys Stream Deck expects."""
    return {
        "ActionID": str(uuidlib.uuid4()),
        "LinkedTitle": True,
        "Name": name or plugin_name,
        "Plugin": {"Name": plugin_name, "UUID": plugin_uuid, "Version": plugin_version},
        "Resources": None,
        "Settings": settings or {},
        "State": 0,
        "States": [{"Image": image, "Title": title}],
        "UUID": plugin_uuid,
    }


def clone_action(template: Button | dict, **settings_overrides) -> dict:
    """Deep-ish copy of an existing action (keeps plugin/States shape valid),
    overriding top-level ``Settings`` keys; regenerates ``ActionID``."""
    data = dict(template.data) if isinstance(template, Button) else dict(template)
    data["ActionID"] = str(uuidlib.uuid4())
    if settings_overrides:
        data["Settings"] = {**(data.get("Settings") or {}), **settings_overrides}
    return data


def _quit_stream_deck() -> None:
    subprocess.run(
        ["osascript", "-e", f'tell application "{APP_NAME}" to quit'],
        capture_output=True, text=True,
    )
    time.sleep(2)


def restart_stream_deck() -> None:
    """Quit (if running) then reopen Elgato Stream Deck.

    Needed after *any* direct edit of the profile JSON files: the running app
    holds profiles in memory and rewrites them (e.g. on quit), so edits made
    while it runs can be silently clobbered.
    """
    _quit_stream_deck()
    subprocess.run(["open", "-a", APP_NAME], check=True)


@contextmanager
def restarted_stream_deck():
    """Quit Stream Deck, yield (edit the JSON files inside), then reopen it.

    .. code-block:: python

        with restarted_stream_deck():
            prof = profile("Default")
            layout = prof.layouts[0]
            layout.set_button("4,3", new_action("com.elgato.streamdeck.system.open",
                                                title="OBS",
                                                settings={"path": "/Applications/OBS.app"}))
            layout.save()
    """
    _quit_stream_deck()
    try:
        yield
    finally:
        subprocess.run(["open", "-a", APP_NAME], check=True)
