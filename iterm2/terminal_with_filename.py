"""Open one local iTerm tab with an editable filename at the first Xonsh prompt."""

import argparse
import base64
import os
from pathlib import Path

import iterm2


async def open_file(connection, path):
    app = await iterm2.async_get_app(connection)
    profile = iterm2.LocalWriteOnlyProfile()
    profile.set_initial_directory_mode(
        iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_CUSTOM
    )
    profile.set_custom_directory(str(path.parent))
    # The iTerm command parser only sees a single opaque token for the path.
    payload = base64.urlsafe_b64encode(os.fsencode(path)).decode("ascii")
    shell = Path.home() / ".local/bin/xonsh"
    profile.set_use_custom_command("Yes")
    profile.set_command(f'/usr/bin/env PIP_ROT_FILE={payload} "{shell}" --login')
    window = app.current_window
    if window:
        created = await window.async_create_tab(profile_customizations=profile)
    else:
        created = await iterm2.Window.async_create(
            connection, profile_customizations=profile
        )
    if created is None:
        raise RuntimeError("iTerm closed the new session during startup")
    await app.async_activate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Example: .venv/bin/python iterm2/terminal_with_filename.py README.md",
    )
    parser.add_argument("file", type=Path)
    path = parser.parse_args().file.absolute()
    if not path.is_file():
        parser.error(f"Expected one existing file: {path}")
    iterm2.run_until_complete(lambda connection: open_file(connection, path))
