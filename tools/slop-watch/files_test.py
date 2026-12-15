from unittest.mock import patch
import subprocess
import pytest

from files import Files, LIMITS, inspect_file, log_action, FD


def sparse(path, size):
    with path.open("wb") as f:
        f.truncate(size)
    return path


@pytest.mark.skipif(not FD.exists(), reason="local fd unavailable")
def test_discovery(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    folder = root / "share/devtools"
    folder.mkdir(parents=True)
    large = sparse(root / ".hidden file", 10**9 + 1)
    log = sparse(root / "events\n.jsonl", 100_000_001)
    other = sparse(root / "skip.log", 100_000_001)
    monkeypatch.setitem(LIMITS, other.name, 200_000_000)
    sparse(root / "small", 10**9)
    (root / "link.log").symlink_to(log)
    check = Files(root)
    alerts, data = check()
    assert set(alerts) == {str(large), str(log)}
    assert not data["files"][str(large)]["log"]
    log.unlink()
    fresh = sparse(folder / "new.log", 200_000_000)
    assert set(check()[0]) == {str(large), str(fresh)}


def test_log_action_guards(tmp_path):
    root = tmp_path.resolve()
    path = sparse(root / "test.log", 100_000_001)
    identity = inspect_file(path, root)["identity"]
    with pytest.raises(ValueError):
        log_action("roll", path, "wrong", root)
    with patch(
        "files.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, b"123", b""),
    ):
        with pytest.raises(ValueError):
            log_action("trash", path, identity, root)
    with patch(
        "files.subprocess.run",
        return_value=subprocess.CompletedProcess([], 1, b"", b""),
    ) as run:
        log_action("trash", path, identity, root)
        assert run.call_args.args[0] == ["/opt/homebrew/bin/trash", "-F", path]
    assert path.exists()


@pytest.mark.skipif(not FD.exists(), reason="macOS local tooling")
def test_roll_closed_log(tmp_path):
    root = tmp_path.resolve()
    path = sparse(root / "test.log", 100_000_001)
    identity = inspect_file(path, root)["identity"]
    with path.open(), pytest.raises(ValueError, match="open"):
        log_action("roll", path, identity, root)
    log_action("roll", path, identity, root)
    assert not path.exists()
    assert next(root.glob("test.log.*")).stat().st_size == 100_000_001
