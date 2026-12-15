"""Bounded-frequency discovery and explicit, user-initiated log actions."""

import os
from pathlib import Path
import stat
import subprocess
import time

LOCAL = Path.home() / ".local"
FD = Path.home() / ".nix-profile/bin/fd"
LOGS = {".log", ".jsonl"}
# Exact paths relative to ~/.local. This sparse VM image is provisioned at 100 GiB.
LIMITS = {
    "share/containers/podman/machine/applehv/podman-machine-default-arm64.raw": 101
    * 2**30
}


def inspect_file(path, root):
    info = path.lstat()
    relative = str(path.relative_to(root))
    log = path.suffix.lower() in LOGS
    limit = LIMITS.get(relative, 100_000_000 if log else 1_000_000_000)
    if stat.S_ISREG(info.st_mode) and info.st_size > limit:
        return dict(
            path=str(path),
            log=log,
            identity=f"{info.st_dev}:{info.st_ino}",
            size=info.st_size,
            limit=limit,
        )


class Files:
    def __init__(self, root=LOCAL):
        self.root = root
        self.known = set()
        self.scanned = None

    def __call__(self):
        now = time.time()
        paths = self.known.copy()
        if self.scanned is None or now - self.scanned >= 1800 or now < self.scanned:
            data = subprocess.check_output(
                [
                    FD,
                    "--threads",
                    "1",
                    "-HI",
                    "-tf",
                    "--size",
                    "+100000000b",
                    "-0",
                    ".",
                    self.root,
                ],
                timeout=120,
            )
            paths = {Path(os.fsdecode(p)) for p in data.split(b"\0") if p}
            self.scanned = now
        paths.update((self.root / "share/devtools").glob("*"))
        records = {}
        for path in sorted(paths):
            try:
                item = inspect_file(path, self.root)
            except FileNotFoundError:
                continue
            if item:
                records[str(path)] = item
        self.known = {Path(p) for p in records}
        return {
            p: f"{Path(p).name} · {r['size'] / 1e6:,.0f} MB (limit {r['limit'] / 1e6:,.0f} MB)"
            for p, r in records.items()
        }, dict(files=records, scan=int(self.scanned))


def log_action(action, path, identity, root=LOCAL):
    # Recheck after the chooser has been open. Never act on a rotated replacement.
    def validate():
        if path.resolve(strict=True) != path or not path.is_relative_to(root):
            raise ValueError("Expected an absolute local path without symlinks")
        item = inspect_file(path, root)
        if not item or not item["log"] or item["identity"] != identity:
            raise ValueError("Log changed or is no longer oversized")

    validate()
    result = subprocess.run(
        ["/usr/sbin/lsof", "-nP", "-t", path], capture_output=True, timeout=10
    )
    if result.stdout or result.stderr or result.returncode != 1:
        raise ValueError("Log is open or could not be checked. Close writers first.")
    validate()
    if action == "trash":
        subprocess.run(["/opt/homebrew/bin/trash", "-F", path], check=True, timeout=30)
    elif action == "roll":
        target = path.with_name(path.name + time.strftime(".%Y%m%d-%H%M%S"))
        subprocess.run(["/bin/mv", "-n", path, target], check=True, timeout=15)
        if path.exists():
            raise ValueError(
                "Archive already exists or log was reopened. Check the folder."
            )
    else:
        raise ValueError("Unknown log action")
