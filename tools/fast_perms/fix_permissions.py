"""Fast, selective ownership/permission fixing for directory trees.

`chown -R` / `chmod -R` on big trees (e.g. /opt/homebrew) take minutes even
when almost nothing needs changing. Instead we walk the tree with `fd`, stat
each entry, and only touch entries that actually mismatch.

Both commands are implicitly recursive: pass a directory and the whole tree
is covered (that is never what you don't want).

Console scripts (see [project.scripts] in pyproject.toml):
    fast_chown user:group path   # recursively chown only mismatched entries
    fast_chmod mode path         # recursively add missing mode bits, e.g. 'u+rw,g+rw'

Module CLI (same thing, plus an assertion mode):
    python fix_permissions.py chown user:group path
    python fix_permissions.py chmod mode path
    python fix_permissions.py assert-perms mode path
"""

from __future__ import annotations

import grp
import os
import pwd
import stat
import sys
import shutil
import subprocess

WHO_TO_SHIFT = {"u": 6, "g": 3, "o": 0}
BIT_VALUES = {"r": 4, "w": 2, "x": 1}


def owner_group_of(path: str | os.PathLike) -> tuple[str, str]:
    """Return (user, group) names for path.

    Uses lstat so symlinks report the LINK's own owner (what `chown -h` acts
    on), not the target's.
    """
    stat_result = os.lstat(path)
    user = pwd.getpwuid(stat_result.st_uid).pw_name
    group = grp.getgrgid(stat_result.st_gid).gr_name
    return user, group


def list_entries(search_path: str | os.PathLike) -> list[str]:
    """All entries under search_path via fd (files, dirs, symlinks; hidden included).

    A single file or symlink path is accepted and returned as-is (implicit
    recursion only matters for directories; a lone entry has nothing to
    recurse into).

    NOTE: fd does not list the search root itself, so we prepend it -- the
    root's own ownership/mode matter just as much as its children's (e.g. a
    cache top dir needs g+w for BOTH accounts to create subdirs in it).
    """
    if os.path.isfile(search_path) or os.path.islink(search_path):
        return [str(search_path)]

    fd_result = subprocess.run(
        ["fd", "--hidden", "--type", "f", "--type", "d", "--type", "l", ".", str(search_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    entries = [line for line in fd_result.stdout.splitlines() if line]
    return [str(search_path), *entries]


def find_mismatches(
    search_path: str | os.PathLike,
    expected_user: str,
    expected_group: str,
    stat_fn=owner_group_of,
) -> list[str]:
    """List entries under search_path whose owner or group is not expected.

    Includes hidden entries, files, dirs, and symlinks (the entry itself).
    """
    all_paths = list_entries(search_path)

    mismatches = []
    for path in all_paths:
        user, group = stat_fn(path)
        if user != expected_user or group != expected_group:
            mismatches.append(path)
    return mismatches


def parse_symbolic_modes(spec: str) -> list[tuple[str, int]]:
    """Parse a chmod-style spec like 'u+rw,g+rw' into [(who, bit), ...].

    who is one of 'u' (user), 'g' (group), 'o' (other).

    Octal specs (e.g. '755', '0644') are deliberately NOT supported: octal
    *sets* the mode (removing bits), which is a footgun this tool avoids.
    """
    import re

    if re.fullmatch(r"0?[0-7]+", spec.strip()):
        raise ValueError(
            f"octal mode specs are not supported (got {spec!r}): "
            "octal SETS the mode and would remove bits. "
            "Use an additive symbolic spec instead, e.g. 'u+rw,g+rw' or 'u+rx,g+rx,o+r'."
        )
    requirements = []
    for clause in spec.split(","):
        clause = clause.strip()
        if not clause:
            continue
        # each clause: <who>+<bits> e.g. u+rw
        who_part, _, bits_part = clause.partition("+")
        if who_part not in WHO_TO_SHIFT or not bits_part:
            raise ValueError(f"unsupported chmod clause: {clause!r} (expected e.g. 'u+rw')")
        for bit_char in bits_part:
            if bit_char not in BIT_VALUES:
                raise ValueError(f"unsupported bit in clause {clause!r}: {bit_char!r}")
            requirements.append((who_part, BIT_VALUES[bit_char]))
    if not requirements:
        raise ValueError(f"no mode bits parsed from {spec!r}")
    return requirements


def missing_bits(path: str | os.PathLike, requirements: list[tuple[str, int]], lstat_fn=os.lstat) -> list[tuple[str, int]]:
    """Which (who, bit) requirements does path's current mode lack?"""
    mode = lstat_fn(path).st_mode
    return [(who, bit) for who, bit in requirements if not (mode & (bit << WHO_TO_SHIFT[who]))]


def find_perms_mismatches(
    search_path: str | os.PathLike,
    required_spec: str,
    lstat_fn=os.lstat,
) -> list[tuple[str, int]]:
    """List entries under search_path missing any bit in required_spec (e.g. 'u+rw,g+rw').

    Returns [(path, mode_octal)] for entries that need a chmod.
    Symlinks are skipped: chmod on macOS follows symlinks (would change the
    target's mode instead), and symlink modes are not meaningful.
    """
    requirements = parse_symbolic_modes(required_spec)
    mismatches = []
    for path in list_entries(search_path):
        if os.path.islink(path):
            continue
        if missing_bits(path, requirements, lstat_fn=lstat_fn):
            mode = lstat_fn(path).st_mode
            mismatches.append((path, stat.S_IMODE(mode)))
    return mismatches


def apply_perms_fix(
    search_path: str | os.PathLike,
    required_spec: str,
    *,
    verbose: bool = True,
    chmod_runner=None,
) -> list[str]:
    """Recursively add missing mode bits to entries under search_path that lack them.

    Only the missing bits are OR'd in; existing bits (including bits outside
    the spec) are never removed. Entries that already match are untouched.
    Symlinks are skipped (see find_perms_mismatches).
    chmod_runner(path, mode) is injectable for tests; defaults to
    make_chmod_runner() (plain chmod, sudo on failure).
    Returns the list of fixed paths.
    """
    requirements = parse_symbolic_modes(required_spec)
    mismatches = find_perms_mismatches(search_path, required_spec)
    if not mismatches:
        if verbose:
            print(f"{search_path} already has {required_spec}, nothing to do")
        return []

    if chmod_runner is None:
        chmod_runner = make_chmod_runner()

    if verbose:
        print(f"fixing {len(mismatches)} entries under {search_path} -> +{required_spec}")
    fixed = []
    for path, current_mode in mismatches:
        lacking = missing_bits(path, requirements)
        bits_to_add = sum(bit << WHO_TO_SHIFT[who] for who, bit in lacking)
        chmod_runner(path, current_mode | bits_to_add)
        fixed.append(path)
    return fixed


def make_chown_runner(use_sudo_on_failure: bool = True):
    """Build the default chown runner: plain `chown -h`, escalating to sudo on failure.

    Ownership changes for other users need root, but when the entry already
    belongs to you the plain chown succeeds and no sudo prompt appears.
    """

    def chown_runner(args):
        try:
            subprocess.run(["chown", "-h", *args], check=True)
        except subprocess.CalledProcessError as error:
            if not use_sudo_on_failure:
                raise
            subprocess.run(["sudo", "chown", "-h", *args], check=True)

    return chown_runner


def make_chmod_runner(use_sudo_on_failure: bool = True):
    """Build the default chmod runner: plain os.chmod, escalating to `sudo chmod` on failure.

    Entries owned by another user (e.g. wes-owned files under /opt/homebrew
    when running as wesdemos) need root; entries you own need no prompt.
    """

    def chmod_runner(path, mode):
        try:
            os.chmod(path, mode)
        except (PermissionError, OSError):
            if not use_sudo_on_failure:
                raise
            # oct(mode)[2:] -> plain octal digits ("664"); BSD chmod rejects the "0o" prefix
            subprocess.run(["sudo", "chmod", oct(mode)[2:], path], check=True)

    return chmod_runner


def fix_permissions_recursively(
    expected_user: str,
    expected_group: str,
    search_path: str | os.PathLike,
    *,
    stat_fn=owner_group_of,
    chown_runner=None,
    verbose: bool = True,
) -> list[str]:
    """Recursively chown only the entries under search_path that mismatch expected user/group.

    Returns the list of fixed paths. chown_runner(command_args) is injectable
    for tests; defaults to make_chown_runner() (plain chown, sudo on failure).
    """
    if shutil.which("fd") is None:
        raise RuntimeError("fd is required but not found on PATH")

    mismatches = find_mismatches(search_path, expected_user, expected_group, stat_fn=stat_fn)
    if not mismatches:
        if verbose:
            print(f"{search_path} already owned by {expected_user}:{expected_group}, nothing to do")
        return []

    if chown_runner is None:
        chown_runner = make_chown_runner()

    if verbose:
        print(f"fixing {len(mismatches)} entries under {search_path} -> {expected_user}:{expected_group}")
    for path in mismatches:
        chown_runner([f"{expected_user}:{expected_group}", path])
    return mismatches


def parse_user_group(spec: str) -> tuple[str, str]:
    """Parse 'user:group' into (user, group)."""
    user, separator, group = spec.partition(":")
    if not separator or not user or not group:
        raise ValueError(f"expected user:group, got {spec!r}")
    return user, group


def build_parser():
    import argparse

    parser = argparse.ArgumentParser(
        prog="fix_permissions",
        description="selectively fix ownership/permissions of directory trees (implicitly recursive)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    chown_parser = subparsers.add_parser(
        "chown",
        help="recursively chown only entries whose owner or group mismatches user:group",
    )
    chown_parser.add_argument("user_group", help="expected owner, e.g. wes:admin")
    chown_parser.add_argument("path", help="directory or file to fix (recursive for directories)")
    chown_parser.add_argument("--quiet", action="store_true")

    chmod_parser = subparsers.add_parser(
        "chmod",
        help="recursively add missing mode bits (e.g. 'u+rw,g+rw') to entries that lack them",
    )
    chmod_parser.add_argument("mode", help="additive mode spec like 'u+rw,g+rw'")
    chmod_parser.add_argument("path", help="directory or file to fix (recursive for directories)")
    chmod_parser.add_argument("--quiet", action="store_true")

    assert_parser = subparsers.add_parser(
        "assert-perms",
        help="assert every entry under path has the mode bits; exits 1 on any mismatch",
    )
    assert_parser.add_argument("mode", help="mode spec like 'u+rw,g+rw'")
    assert_parser.add_argument("path")

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)

    try:
        if args.command == "chown":
            expected_user, expected_group = parse_user_group(args.user_group)
            fix_permissions_recursively(
                expected_user,
                expected_group,
                args.path,
                verbose=not args.quiet,
            )
        elif args.command == "chmod":
            apply_perms_fix(args.path, args.mode, verbose=not args.quiet)
        elif args.command == "assert-perms":
            mismatches = find_perms_mismatches(args.path, args.mode)
            if mismatches:
                print(f"PERMS ASSERTION FAILED: {len(mismatches)} entries under {args.path} missing {args.mode}:")
                for path, mode in mismatches[:20]:
                    print(f"  {oct(mode)} {path}")
                if len(mismatches) > 20:
                    print(f"  ... and {len(mismatches) - 20} more")
                sys.exit(1)
            print(f"OK: all entries under {args.path} have {args.mode}")
    except ValueError as error:
        # bad user:group or bad mode spec: clean message, no traceback
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)


def fast_chown():
    """Console-script entry point: fast_chown user:group path"""
    main(["chown", *sys.argv[1:]])


def fast_chmod():
    """Console-script entry point: fast_chmod mode path"""
    main(["chmod", *sys.argv[1:]])


if __name__ == "__main__":
    main()
