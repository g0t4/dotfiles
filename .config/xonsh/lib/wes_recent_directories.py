"""Insert shared z-history directories into commands without changing cwd."""

import subprocess


def pick_recent_directory(history, runner, query, cwd):
    entries = sorted(history.entries(), key=lambda entry: entry.frecency, reverse=True)
    paths = list(dict.fromkeys(str(entry.path) for entry in entries))
    if not paths:
        return None
    result = runner(
        [
            "fzf",
            "--height",
            "50%",
            "--border",
            "--read0",
            "--print0",
            "--no-multi",
            "--tiebreak=index",
            "--header",
            "z directories · frecency · insert path (no cd)",
            "--query",
            query,
        ],
        input="".join(path + "\0" for path in paths),
        stdout=subprocess.PIPE,
        text=True,
        cwd=cwd,
    )
    selected = result.stdout.removesuffix("\0") if result.returncode == 0 else None
    return selected if selected in paths else None
