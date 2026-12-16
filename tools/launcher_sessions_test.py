from pathlib import Path
import sqlite3
import json
import pytest
import launcher_sessions as sessions


def test_local_index(tmp_path):
    db = sqlite3.connect(tmp_path / "state_5.sqlite")
    db.execute("create table threads(id,name,title,cwd,updated_at,archived,source)")
    db.executemany(
        "insert into threads values(?,?,?,?,?,?,?)",
        [
            ("1", "trace-reviews", "old", "/dir with spaces", 1, 0, "cli"),
            ("2", "", "Other", "/dir", 2, 0, "vscode"),
            ("3", "", "Hidden", "/dir", 3, 1, "cli"),
            ("4", "", "Child", "/dir", 4, 0, "subagent"),
        ],
    )
    db.commit()
    db.close()
    rows = list(sessions.codex_rows(tmp_path))
    assert [r[:2] for r in rows] == [("2", "Other"), ("1", "trace-reviews")]


def test_saved_directory(tmp_path):
    sid = "a" * 32
    message = {"role": "system", "content": "Initial working directory: ~/a b"}
    (tmp_path / (sid + ".json")).write_text(
        json.dumps(
            dict(
                version=1,
                conversation_id=sid,
                title="Saved",
                created_at="today",
                updated_at="today",
                messages=[dict(message=message, metadata={})],
            )
        )
    )
    assert next(sessions.clanker_rows(tmp_path))[2] == str(Path.home() / "a b")


def test_resume_uses_id_only():
    sid = "12345678-1234-1234-1234-123456789abc"
    assert sessions.command("codex", sid) == f"codex --yolo --no-daemon resume {sid}"
    assert (
        sessions.command("clanker", "f" * 32)
        == f"clanker manage restore {'f' * 32} && clanker"
    )
    with pytest.raises(ValueError):
        sessions.command("codex", sid + "; echo nope")


@pytest.mark.skipif(
    not Path("/opt/homebrew/bin/fzf").exists(), reason="Homebrew fzf required"
)
def test_fuzzy():
    rows = {"1": dict(id="1", title="trace-reviews", cwd="/a b", updated="today")}
    assert sessions.search(rows, "Trace Review") == list(rows.values())
    assert sessions.search(rows, "unrelated") == []


def test_repositories(tmp_path):
    first = tmp_path / "owner" / "example project"
    (first / ".git").mkdir(parents=True)
    (first / "nested" / ".git").mkdir(parents=True)
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / ".git").touch()
    assert [r["cwd"] for r in sessions.repositories(tmp_path).values()] == [
        str(first),
        str(worktree),
    ]


@pytest.mark.parametrize(
    "kind,line", [("codex", "codex --yolo --no-daemon"), ("clanker", "clanker")]
)
def test_new_session(monkeypatch, tmp_path, kind, line):
    import asyncio
    import iterm2
    from unittest.mock import AsyncMock

    create = AsyncMock()
    monkeypatch.setattr(sessions, "new_tab", create)
    monkeypatch.setattr(sessions.subprocess, "run", lambda *a, **kw: None)
    monkeypatch.setattr(
        iterm2, "run_until_complete", lambda fn, **kw: asyncio.run(fn(None))
    )
    monkeypatch.setattr(
        sessions.sys, "argv", ["launcher_sessions.py", "new", kind, "--", str(tmp_path)]
    )
    sessions.main()
    create.assert_awaited_once_with(None, str(tmp_path), line)
