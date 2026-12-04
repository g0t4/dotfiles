import os
from pathlib import Path


def link_xonsh_config() -> None:
    home = Path.home()
    xonsh_link = home / ".config" / "xonsh"
    source = Path(os.getenv("WES_DOTFILES")) / ".config" / "xonsh"

    if xonsh_link.exists() and xonsh_link.resolve() == source.resolve():
        # print("xonsh is good")
        return

    if xonsh_link.exists():
        print(f"warning: {xonsh_link} points to {xonsh_link.resolve()} instead of {source} - leaving it alone")
        print("try `trash ~/.config/xonsh` and then re-run symlinks")
        raise SystemExit(1)

    print("symlinking ~/.config/xonsh")
    xonsh_link.parent.mkdir(parents=True, exist_ok=True)
    xonsh_link.symlink_to(source)


link_xonsh_config()
