#!/usr/bin/env python3
"""Check or create the symlinks managed by this checkout."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys


@dataclass(frozen=True)
class DesiredLink:
    destination: Path
    source: Path
    target_is_directory: bool


def desired_links(repo: Path, home: Path) -> tuple[DesiredLink, ...]:
    return (
        DesiredLink(home / ".config" / "xonsh", repo / ".config" / "xonsh", target_is_directory=True),
        DesiredLink(
            home / "bin" / "git-commit-with-function-context",
            repo / "git" / "git-commit-with-function-context",
            target_is_directory=False,
        ),
        DesiredLink(
            home / "bin" / "git-prune-unpushed-reflog",
            repo / "git" / "git-prune-unpushed-reflog",
            target_is_directory=False,
        ),
        DesiredLink(home / "bin" / "git-tail", repo / "git" / "git-tail", target_is_directory=False),
    )


def reconcile_link(link: DesiredLink, *, check: bool) -> bool:
    destination, source = link.destination, link.source
    try:
        source_exists = source.is_dir() if link.target_is_directory else source.is_file()
        if not source_exists:
            expected = "directory" if link.target_is_directory else "file"
            print(f"Missing source {expected}: {source}", file=sys.stderr)
            return False

        if destination.is_symlink():
            target = destination.readlink()
            try:
                resolved = destination.resolve(strict=True)
            except FileNotFoundError:
                print(f"Broken symlink: {destination} -> {target} (expected {source})", file=sys.stderr)
                return False
            if resolved == source.resolve():
                return True
            print(
                f"Conflicting symlink: {destination} -> {target} (expected {source})",
                file=sys.stderr,
            )
            return False
        if destination.exists():
            print(f"Destination already exists: {destination} (expected a symlink to {source})", file=sys.stderr)
            return False
        if check:
            print(f"Missing symlink: {destination} -> {source}", file=sys.stderr)
            return False

        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.symlink_to(source, target_is_directory=link.target_is_directory)
        print(f"Created symlink: {destination} -> {source}")
        return True
    except (OSError, RuntimeError) as error:
        print(f"Could not check or create {destination}: {error}", file=sys.stderr)
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report differences without creating links")
    args = parser.parse_args()
    links = desired_links(Path(__file__).resolve().parents[1], Path.home())
    results = [reconcile_link(link, check=args.check) for link in links]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
