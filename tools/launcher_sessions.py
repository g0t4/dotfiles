"""Search local conversation metadata and resume a selected ID in a new iTerm tab."""

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, str(Path(__file__).with_name("clanker_mode")))
from clanker_saved import SavedConversations  # noqa: E402

HOME = Path.home()
CODEX = Path(os.environ.get("CODEX_HOME", HOME / ".codex"))
SAVED = HOME / ".local/state/nvim/ask-openai/clanker_mode/saved"


def codex_rows(root):
    databases = [p for p in root.glob("state_*.sqlite") if p.stem[6:].isdigit()]
    if not databases:
        raise FileNotFoundError("Codex index unavailable")
    path = max(databases, key=lambda p: int(p.stem[6:]))
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        for sid, title, cwd, updated in db.execute("""
            SELECT id,coalesce(nullif(name,''),substr(title,1,160)),cwd,updated_at
            FROM threads WHERE archived=0 AND source IN ('cli','vscode')
            AND (name <> '' OR title <> '') ORDER BY updated_at DESC
        """):
            yield (
                sid,
                title,
                cwd,
                datetime.fromtimestamp(updated).strftime("%Y-%m-%d %H:%M"),
            )
    finally:
        db.close()


def clanker_rows(root):
    for item in SavedConversations(root).list():
        first = item["messages"][0]["message"]
        cwd = HOME
        if first["role"] == "system":
            match = re.search(
                r"^Initial working directory: (.+)$", str(first["content"]), re.M
            )
            if match:
                cwd = Path(match[1]).expanduser()
        yield (
            item["conversation_id"],
            item["title"],
            str(cwd),
            item["updated_at"][:16].replace("T", " "),
        )


def entries(kind):
    rows = codex_rows(CODEX) if kind == "codex" else clanker_rows(SAVED)
    return {
        sid: dict(id=sid, title=" ".join(title.split()), cwd=cwd, updated=updated)
        for sid, title, cwd, updated in rows
    }


def repositories(root):
    paths = []
    for directory, children, files in os.walk(root):
        path = Path(directory)
        if ".git" in children or ".git" in files:
            paths.append(path)
            children.clear()
        elif len(path.relative_to(root).parts) >= 4:
            children.clear()
        else:
            children[:] = [name for name in children if not name.startswith(".")]
    return {
        str(i): dict(id=str(i), title=p.name, cwd=str(p), updated="")
        for i, p in enumerate(sorted(paths))
    }


def search(rows, query):
    if not query.strip():
        return list(rows.values())[:30]
    lines = "".join(
        f"{i['id']}\t{i['title']}\t{' '.join(i['cwd'].split())}\t{i['updated']}\n"
        for i in rows.values()
    )
    result = subprocess.run(
        ["/opt/homebrew/bin/fzf", "-i", "--filter=" + query],
        input=lines,
        text=True,
        capture_output=True,
        timeout=3,
        env={
            **os.environ,
            "FZF_DEFAULT_OPTS": "",
            "FZF_DEFAULT_OPTS_FILE": "/dev/null",
        },
    )
    if result.returncode not in (0, 1):
        raise RuntimeError("fzf filter failed")
    return [rows[line.split("\t", 1)[0]] for line in result.stdout.splitlines()[:30]]


def command(kind, sid):
    if kind == "codex" and re.fullmatch(
        r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", sid
    ):
        return f"codex --yolo --no-daemon resume {sid}"
    if kind == "clanker" and re.fullmatch(r"[a-f0-9]{32}", sid):
        return f"clanker manage restore {sid} && clanker"
    raise ValueError("Invalid session ID")


async def new_tab(connection, cwd, line):
    import iterm2

    app = await iterm2.async_get_app(connection)
    window = app.current_terminal_window or next(iter(app.terminal_windows), None)
    profile = iterm2.LocalWriteOnlyProfile()
    profile.set_custom_directory(cwd)
    profile.set_initial_directory_mode(
        iterm2.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_CUSTOM
    )
    if window:
        tab = await window.async_create_tab(profile_customizations=profile)
    else:
        window = await iterm2.Window.async_create(
            connection, profile_customizations=profile
        )
        tab = window.current_tab
    await tab.current_session.async_send_text(line + "\n")
    await tab.async_activate()
    await app.async_activate(raise_all_windows=False)
    return tab


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog='Examples: search codex "trace review" or open clanker ID',
    )
    parser.add_argument("action", choices=["search", "open", "repos", "new"])
    parser.add_argument("kind", choices=["codex", "clanker"])
    parser.add_argument("value")
    args = parser.parse_args()
    if args.action in ("repos", "search"):
        rows = (
            repositories(HOME / "repos")
            if args.action == "repos"
            else entries(args.kind)
        )
        print(json.dumps(search(rows, args.value)))
        return
    if args.action == "new":
        line = "codex --yolo --no-daemon" if args.kind == "codex" else "clanker"
        cwd = args.value
    else:
        line = command(args.kind, args.value)
        cwd = entries(args.kind)[args.value]["cwd"]
    if not Path(cwd).is_absolute() or not Path(cwd).is_dir():
        sys.exit("Session directory unavailable")
    import iterm2

    subprocess.run(["/usr/bin/open", "-g", "-a", "iTerm"], check=True)

    async def launch(connection):
        await new_tab(connection, cwd, line)

    iterm2.run_until_complete(launch, retry=True)


if __name__ == "__main__":
    main()
