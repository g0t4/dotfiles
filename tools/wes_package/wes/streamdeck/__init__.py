"""Python access to Elgato Stream Deck profile JSON files.

See :mod:`wes.streamdeck.profiles` for the on-disk layout & the big warning
about restarting Stream Deck around JSON edits.

Quick start::

    from wes.streamdeck import profile, list_profiles, new_action, clone_action

    for p in list_profiles():
        print(p)

    obs = profile("Default")             # name or uuid-prefix
    close = obs.find(title="Close")[0]   # the OBS "Close" button
    for b in obs.find(contains="OBS"):
        print(b.pos, b.name, b.title, b.path)

    from wes.streamdeck import restarted_stream_deck
    with restarted_stream_deck():
        layout = profile("Default").current_page
        layout.set_button("4,3", new_action(
            "com.elgato.streamdeck.system.open",
            title="OBS", settings={"path": "/Applications/OBS.app"}))
        layout.save()
"""

from .hotkeys import hotkey
from .profiles import (
    APP_NAME,
    Button,
    DeviceLayout,
    Profile,
    ProfilesDirNotFound,
    clone_action,
    create_profile,
    device_names,
    list_profiles,
    new_action,
    profile,
    profiles_dir,
    restart_stream_deck,
    restarted_stream_deck,
)

__all__ = [
    "APP_NAME",
    "Button",
    "DeviceLayout",
    "Profile",
    "ProfilesDirNotFound",
    "clone_action",
    "create_profile",
    "device_names",
    "hotkey",
    "list_profiles",
    "new_action",
    "profile",
    "profiles_dir",
    "restart_stream_deck",
    "restarted_stream_deck",
]
