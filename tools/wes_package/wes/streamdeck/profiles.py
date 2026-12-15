"""Read & modify Elgato Stream Deck profile JSON files.

Profiles live as ``<UUID>.sdProfile`` bundles. On this machine the canonical
copy is *symlinked* into the Dropbox sync dir (so it is backed up & synced).
The location is resolved from the environment -- never hardcode it:

1. ``$STREAMDECK_PROFILES_DIR`` if set (exact dir containing ``*.sdProfile``)
2. ``$dropbox_sync_dir`` + ``/streamdeck/symlinked/ProfilesV3``

Bundle layout (Stream Deck 4.x, "ProfilesV3")::

    <PROFILE_UUID>.sdProfile/
      manifest.json                  # {"Name": "OBS", ...} profile name
      Profiles/
        <PAGE_UUID>/manifest.json  # one per page or folder on the device
        <PAGE_UUID>/Images/*.png   # key images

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
   Use :func:`restarted_stream_deck` (quit -> edit -> reopen) when modifying;
   the app must be quit *before* editing,
   otherwise it can clobber your changes when it exits.
"""

from __future__ import annotations

import copy
import json
import os
import plistlib
import subprocess
import tempfile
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
    controller: str = "Keypad"
    child_path: tuple[int, ...] = ()

    def children(self) -> Iterator[Button]:
        """Direct child actions, including those wrapped in multi-action groups."""

        def walk(node, path):
            for i, child in enumerate(node.get("Actions") or []):
                indices = (*path, i)
                if child.get("UUID"):
                    yield Button(
                        self.profile,
                        self.layout,
                        self.pos,
                        child,
                        self.controller,
                        indices,
                    )
                else:
                    yield from walk(child, indices)

        yield from walk(self.data, self.child_path)

    def walk(self) -> Iterator[Button]:
        yield self
        for child in self.children():
            yield from child.walk()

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
    """One page or folder. Legacy device_uuid is the page ID."""

    profile: "Profile"
    device_uuid: str
    manifest_path: Path
    _data: dict = field(repr=False)

    @property
    def controllers(self) -> list[dict]:
        return self._data.get("Controllers") or []

    @property
    def page_uuid(self) -> str:
        return self.device_uuid

    def buttons(self, *, controller=None, recursive=False) -> Iterator[Button]:
        for source in self.controllers:
            kind = source.get("Type", "Keypad")
            if controller is not None and kind != controller:
                continue
            for pos, action in sorted(
                (source.get("Actions") or {}).items(),
                key=lambda kv: tuple(int(part) for part in kv[0].split(",")),
            ):
                button = Button(self.profile, self, pos, action, kind)
                if recursive:
                    yield from button.walk()
                else:
                    yield button

    def find(
        self,
        *,
        title: str | None = None,
        name: str | None = None,
        label: str | None = None,
        contains: str | None = None,
        controller=None,
        recursive=False,
    ) -> list[Button]:
        """Find buttons by title / action name / KM label, or a case-insensitive
        substring of the whole action JSON (``contains``)."""
        found = []
        for btn in self.buttons(controller=controller, recursive=recursive):
            if title is not None and title.lower() not in btn.title.lower():
                continue
            if name is not None and name.lower() not in btn.name.lower():
                continue
            if label is not None and label.lower() not in btn.label.lower():
                continue
            if (
                contains is not None
                and contains.lower() not in json.dumps(btn.data).lower()
            ):
                continue
            found.append(btn)
        return found

    def _controller(self, kind):
        for source in self.controllers:
            if source.get("Type", "Keypad") == kind:
                return source
        raise KeyError(f"Page has no {kind} controller")

    def set_button(self, pos: str, action: dict, *, controller="Keypad") -> None:
        source = self._controller(controller)
        if source.get("Actions") is None:
            source["Actions"] = {}
        source["Actions"][pos] = action

    def remove_button(self, pos: str, *, controller="Keypad") -> None:
        (self._controller(controller).get("Actions") or {}).pop(pos, None)

    def save(self) -> None:
        _write(self.manifest_path, self._data)


def _write(path, data):
    payload = json.dumps(data, indent=2) + "\n"
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(payload)
    Path(f.name).replace(path)


def device_names():
    """macOS device identifiers to user-assigned names."""
    try:
        prefs = plistlib.loads(
            subprocess.check_output(
                ["defaults", "export", "com.elgato.StreamDeck", "-"],
                stderr=subprocess.DEVNULL,
            )
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        return {}
    return {
        uid: info["DeviceName"]
        for uid, info in prefs.get("Devices", {}).items()
        if isinstance(info, dict) and info.get("DeviceName")
    }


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
                out.append(
                    DeviceLayout(
                        profile=self,
                        device_uuid=device_dir.name,
                        manifest_path=manifest,
                        _data=json.loads(manifest.read_text()),
                    )
                )
        return out

    @property
    def device_id(self):
        return self._top_manifest["Device"]["UUID"]

    @property
    def app(self):
        return self._top_manifest.get("AppIdentifier", "")

    def set_app(self, path):
        if str(path) == "*":
            raise ValueError("Use Stream Deck to change the default profile")
        self._top_manifest["AppIdentifier"] = str(path)
        _write(self.manifest_path, self._top_manifest)

    @property
    def current_page(self):
        current = self._top_manifest["Pages"]["Current"]
        for page in self.layouts:
            if page.page_uuid.lower() == current.lower():
                return page
        raise KeyError(f"Missing current page {current}")

    def buttons(self, **kwargs) -> Iterator[Button]:
        for layout in self.layouts:
            yield from layout.buttons(**kwargs)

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
        out.append(
            Profile(
                uuid=bundle.name[: -len(".sdProfile")],
                dir=bundle,
                name=top.get("Name") or bundle.name,
                _top_manifest=top,
            )
        )
    return sorted(out, key=lambda p: p.name.lower())


def profile(name_or_uuid: str, *, device=None) -> Profile:
    """Lookup by name or UUID prefix, optionally scoped to device name or ID."""
    needle = name_or_uuid.lower()
    matches = [
        p
        for p in list_profiles()
        if p.name.lower() == needle or p.uuid.lower().startswith(needle)
    ]
    if device is not None:
        if not any(p.device_id == device for p in matches):
            names = device_names()
            matches = [p for p in matches if names.get(p.device_id) == device]
        else:
            matches = [p for p in matches if p.device_id == device]
    if len(matches) > 1:
        raise ValueError(
            f"Ambiguous profile {name_or_uuid!r}, specify device or longer UUID prefix"
        )
    if not matches:
        raise KeyError(f"No profile matching {name_or_uuid!r}")
    return matches[0]


def create_profile(name: str, *, like: Profile, app: str | Path = "") -> Profile:
    """Create a blank single-page profile with the template device's controllers."""
    root = profiles_dir()
    if str(app) == "*":
        raise ValueError("Use Stream Deck to change the default profile")
    for p in list_profiles():
        if p.device_id == like.device_id and (
            p.name.casefold() == name.casefold() or (app and p.app == str(app))
        ):
            raise FileExistsError(p.dir)
    uid, base, page = (str(uuidlib.uuid4()) for _ in range(3))
    top = dict(
        Name=name,
        Device=copy.deepcopy(like._top_manifest["Device"]),
        AppIdentifier=str(app),
        Version=like._top_manifest["Version"],
        Pages=dict(Current=page, Default=base, Pages=[page]),
    )
    controllers = [
        {"Type": c["Type"], "Actions": None} for c in like.current_page.controllers
    ]
    dest = root / (uid.upper() + ".sdProfile")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp) / "profile"
        for layer in (page, base):
            path = folder / "Profiles" / layer.upper()
            (path / "Images").mkdir(parents=True)
            _write(
                path / "manifest.json",
                {"Controllers": controllers, "Icon": "", "Name": ""},
            )
        _write(folder / "manifest.json", top)
        folder.rename(dest)
    return Profile(uid.upper(), dest, name, top)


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
    """Deep copy of an existing action (keeps plugin/States shape valid),
    overriding top-level ``Settings`` keys; regenerates ``ActionID``."""
    data = copy.deepcopy(template.data if isinstance(template, Button) else template)

    def rekey(node):
        if "ActionID" in node or node is data:
            node["ActionID"] = str(uuidlib.uuid4())
        for child in node.get("Actions") or []:
            rekey(child)

    rekey(data)
    if settings_overrides:
        data["Settings"] = {**(data.get("Settings") or {}), **settings_overrides}
    return data


def _quit_stream_deck() -> None:
    subprocess.run(
        ["osascript", "-e", f'tell application "{APP_NAME}" to quit'],
        capture_output=True,
        text=True,
    )
    deadline = time.monotonic() + 12
    while True:
        result = subprocess.run(["pgrep", "-x", "Stream Deck"], capture_output=True)
        if result.returncode == 1:
            return
        result.check_returncode()
        if time.monotonic() >= deadline:
            raise TimeoutError("Stream Deck is still running. No profiles edited.")
        time.sleep(0.2)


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
