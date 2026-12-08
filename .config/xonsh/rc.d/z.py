"""Native xonsh z: frecency directory tracking and semantic retrieval."""

from xonsh.built_ins import XSH
from xonsh.events import events

aliases = XSH.aliases

import asyncio
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from xonsh.dirstack import cd as _xonsh_cd

from wes_z import ZDatabase, ZError
from wes_semantic_history import InferenceClient
from wes_semantic_z import SemanticZ

_wes_z_db = ZDatabase()
_wes_semantic_z = SemanticZ(InferenceClient())

_Z_HELP = """\
Usage: z [-celrth] string1 string2...

         -c --clean    Removes directories that no longer exist from $Z_DATA
         -d --dir      Opens matching directory using system file manager.
         -e --echo     Prints best match, no cd
         -l --list     List matches and scores, no cd
         -p --purge    Delete all entries from $Z_DATA
         -r --rank     Search by rank
         -t --recent   Search by recency
         -x --delete   Removes the current directory from $Z_DATA
         -h --help     Print this help

         --pin PATH     Pin a directory (always ranks first)
         --unpin PATH   Remove pin from a directory
         --pins         List all pinned directories
"""

_Z_FLAGS = {
    "-c": "clean", "--clean": "clean",
    "-d": "dir", "--dir": "dir", "--directory": "dir",
    "-e": "echo", "--echo": "echo",
    "-h": "help", "--help": "help",
    "-l": "list", "--list": "list",
    "-p": "purge", "--purge": "purge",
    "-r": "rank", "--rank": "rank",
    "-t": "recent", "--recent": "recent",
    "-x": "delete", "--delete": "delete",
    "--pin": "pin",
    "--unpin": "unpin",
    "--pins": "pins",
}


def _wes_z_alias(args, stdin=None, stdout=None, stderr=None, **_):
    output_stream = stdout or sys.stdout
    error_stream = stderr or sys.stderr

    # Git/HTTP URLs → clone-then-cd via wcl
    if any(re.search(r"(?:https://[^/]+/.+|git@[^:]+:.+)", argument) for argument in args):
        wcl = aliases.get("wcl")
        if isinstance(wcl, list) and len(wcl) == 1:
            wcl = wcl[0]
        if not callable(wcl):
            print("z: wcl alias is unavailable", file=error_stream)
            return 1
        with tempfile.TemporaryFile(mode="w+") as path_output:
            return_code = wcl(
                ["--path-only", *args], stdin=stdin, stdout=path_output, stderr=stderr
            )
            path_output.seek(0)
            raw_path = path_output.read().strip()
        if return_code:
            return return_code
        if not raw_path:
            print("z: wcl returned no repository path", file=error_stream)
            return 1
        destination = Path(raw_path).expanduser()
        if not destination.is_dir():
            return wcl(["--cd", *args], stdin=stdin, stdout=stdout, stderr=stderr)
        cd_stdout, cd_stderr, return_code = _xonsh_cd([str(destination)])
        if cd_stdout:
            print(cd_stdout, end="", file=output_stream)
        if cd_stderr:
            print(cd_stderr, end="", file=error_stream)
        return return_code

    # Parse flags
    flags: set[str] = set()
    query_args: list[str] = []
    for argument in args:
        flag = _Z_FLAGS.get(argument)
        if flag:
            flags.add(flag)
        else:
            query_args.append(argument)

    if "help" in flags:
        print(_Z_HELP, file=output_stream)
        return 0

    if "clean" in flags:
        removed = _wes_z_db.clean()
        print(f"{removed} entries cleaned from {_wes_z_db.path}", file=output_stream)
        return 0

    if "purge" in flags:
        _wes_z_db.purge()
        print(f"{_wes_z_db.path} purged!", file=output_stream)
        return 0

    if "delete" in flags:
        _wes_z_db.delete(os.getcwd())
        return 0

    if "pins" in flags:
        pinned = _wes_z_db.pinned()
        if not pinned:
            print("z: no pinned directories", file=output_stream)
            return 0
        for entry in pinned:
            print(f"{entry.frecency:<10} {entry.path}", file=output_stream)
        return 0

    if not query_args:
        print("z: no query provided", file=error_stream)
        return 1

    try:
        rank_only = "rank" in flags
        recent_only = "recent" in flags

        if "list" in flags:
            try:
                matches = _wes_z_db.list_matches(
                    query_args, rank_only=rank_only, recent_only=recent_only
                )
            except ZError as error:
                print(f"z: {error}", file=error_stream)
                return 1
            if not matches:
                print(f"z: no match for: {' '.join(query_args)}", file=error_stream)
                return 1
            for score, path in matches:
                print(f"{score:<10} {path}", file=output_stream)
            return 0

        destination = _wes_z_db.resolve(
            query_args, rank_only=rank_only, recent_only=recent_only
        )

        if "echo" in flags:
            print(destination, file=output_stream)
            return 0

        if "dir" in flags:
            for opener in ("open", "xdg-open"):
                try:
                    return subprocess.run([opener, str(destination)]).returncode
                except FileNotFoundError:
                    continue
            print("z: no file manager found (open/xdg-open)", file=error_stream)
            return 1

        if "pin" in flags:
            if _wes_z_db.pin(destination):
                print(f"pinned: {destination}", file=output_stream)
                return 0
            print(f"z: failed to pin {destination}", file=error_stream)
            return 1

        if "unpin" in flags:
            if _wes_z_db.unpin(destination):
                print(f"unpinned: {destination}", file=output_stream)
                return 0
            print(f"z: failed to unpin {destination}", file=error_stream)
            return 1

    except ZError as error:
        print(f"z: {error}", file=error_stream)
        # Interactive fallback: fzf picker from pinned directories
        suggestions = _wes_z_db.suggest(query_args, limit=20)
        if suggestions:
            query = " ".join(query_args)
            try:
                fzf = subprocess.run(
                    [
                        "fzf",
                        "--height", "50%",
                        "--border",
                        "--header", "Suggestions from pinned directories",
                        "--query", query,
                    ],
                    input="".join(f"{path}\n" for path in suggestions),
                    stdout=subprocess.PIPE,
                    text=True,
                )
                if fzf.returncode == 0 and fzf.stdout.strip():
                    selected = Path(fzf.stdout.strip())
                    cd_stdout, cd_stderr, return_code = _xonsh_cd([str(selected)])
                    if cd_stdout:
                        print(cd_stdout, end="", file=output_stream)
                    if cd_stderr:
                        print(cd_stderr, end="", file=error_stream)
                    return return_code
            except (FileNotFoundError, subprocess.SubprocessError) as fzf_error:
                print(f"z: fzf unavailable: {fzf_error}", file=error_stream)
                # Fall back to printing suggestions
                print("\nz: suggestions:", file=error_stream)
                for path in suggestions:
                    print(f"  {path}", file=error_stream)
        return 1

    cd_stdout, cd_stderr, return_code = _xonsh_cd([str(destination)])
    if cd_stdout:
        print(cd_stdout, end="", file=output_stream)
    if cd_stderr:
        print(cd_stderr, end="", file=error_stream)
    return return_code


aliases["z"] = _wes_z_alias


def _wes_zr_alias(args, stdout=None, stderr=None, **_):
    output_stream = stdout or sys.stdout
    error_stream = stderr or sys.stderr
    arguments = list(args)
    show_list = "--list" in arguments or "-l" in arguments
    use_frecency = "--no-frecency" not in arguments
    arguments = [
        value
        for value in arguments
        if value not in {"--list", "-l", "--frecency", "--no-frecency"}
    ]
    query = " ".join(arguments).strip()
    if not query:
        print(
            "usage: zr [--list] [--frecency|--no-frecency] DESCRIPTION",
            file=error_stream,
        )
        return 2
    try:
        entries = _wes_z_db.entries()
        matches = asyncio.run(
            _wes_semantic_z.retrieve(query, entries, use_frecency=use_frecency)
        )
    except (ZError, OSError, TimeoutError, ValueError) as error:
        print(f"zr: {error}", file=error_stream)
        return 1
    if not matches:
        print(f"zr: no directory matched: {query}", file=error_stream)
        return 1
    if show_list:
        for match in matches:
            print(
                f"{match.score:.3f}  semantic={match.semantic_rank:<2} "
                f"frecency={match.frecency_rank:<2}  {match.path}",
                file=output_stream,
            )
        return 0

    destination = matches[0].path
    if not destination.is_dir():
        print(f"zr: result is not a directory: {destination}", file=error_stream)
        return 1
    cd_stdout, cd_stderr, return_code = _xonsh_cd([str(destination)])
    if cd_stdout:
        print(cd_stdout, end="", file=output_stream)
    if cd_stderr:
        print(cd_stderr, end="", file=error_stream)
    return return_code


aliases["zr"] = _wes_zr_alias


@events.on_chdir
def _wes_z_record_directory(olddir, newdir, **_):
    _wes_z_db.record(newdir)
