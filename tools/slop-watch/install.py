"""Install this checkout as a per-user macOS login agent."""

import argparse
import os
from pathlib import Path
import plistlib
import subprocess

here = Path(__file__).resolve().parent
home = Path.home()
label = "com.g0t4.slop-watch"
domain = f"gui/{os.getuid()}"
plist = home / f"Library/LaunchAgents/{label}.plist"
cli = home / ".local/bin/slop-watch"
script = here / "slop-watch"

parser = argparse.ArgumentParser(
    description=__doc__,
    epilog="""Install or reload
  .venv/bin/python tools/slop-watch/install.py
Stop and remove the login agent and CLI link
  .venv/bin/python tools/slop-watch/install.py --remove
""",
    formatter_class=argparse.RawDescriptionHelpFormatter,
)
parser.add_argument("--remove", action="store_true")
args = parser.parse_args()
if cli.exists() and cli.resolve() != script:
    parser.error(f"{cli} already exists")
if not args.remove:
    subprocess.run([script, "check"], check=True)
if (
    subprocess.run(
        ["launchctl", "print", f"{domain}/{label}"], capture_output=True
    ).returncode
    == 0
):
    subprocess.run(["launchctl", "bootout", f"{domain}/{label}"], check=True)
if args.remove:
    plist.unlink(missing_ok=True)
    if cli.is_symlink() and cli.resolve() == script:
        cli.unlink()
else:
    cli.parent.mkdir(exist_ok=True, parents=True)
    if not cli.is_symlink():
        cli.symlink_to(script)
    plist.parent.mkdir(exist_ok=True, parents=True)
    plist.write_bytes(
        plistlib.dumps(
            dict(
                Label=label,
                ProgramArguments=[str(script), "run"],
                RunAtLoad=True,
                KeepAlive=True,
                ThrottleInterval=30,
                ProcessType="Background",
                LowPriorityIO=True,
                StandardErrorPath=str(home / "Library/Logs/slop-watch.stderr.log"),
            )
        )
    )
    subprocess.run(["launchctl", "bootstrap", domain, plist], check=True)
