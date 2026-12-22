from pathlib import Path
import subprocess

import pytest

from wes.diff.__main__ import main


def view(cap, *args):
    assert main(["--functions", "--color", "never", *args]) == 0
    return cap.readouterr().out.decode()


def test_swap_and_shift(tmp_path, capsysbinary):
    a, b = tmp_path / "old.py", tmp_path / "new.py"
    first = "def build():\n    return make()\n"
    second = "def test():\n    return check()\n"
    a.write_text(first + second)
    b.write_text(second + first)
    result = view(capsysbinary, str(a), str(b))
    assert result.count("reordered") == 2
    assert "edited" not in result
    b.write_text("import sys\n" + first + second)
    result = view(capsysbinary, str(a), str(b))
    assert "reordered" not in result and "outside" in result


def test_directory_move_edit_and_uncertain_identity(tmp_path, capsysbinary):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "old.py").write_text(
        "LIMIT = 2\n@cache\nasync def total(x):\n    return x + 1\n"
    )
    (b / "new.py").write_text(
        "LIMIT = 2\n@cache\nasync def total(x, y):\n    return x + y\n"
    )
    for directory in (a, b):
        for i in (1, 2):
            (directory / f"{directory.name}{i}.py").write_text("def run(): pass\n")
    result = view(capsysbinary, "-y", str(a), str(b))
    assert "LIMIT" in result and "moved" in result
    assert "total" in result and "signature" in result and "body" in result
    assert "return x + 1" in result and "return x + y" in result
    assert result.count("added") == result.count("removed") == 2


def test_git_sources(tmp_path, monkeypatch, capsysbinary):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            check=True,
        )

    git("init", "-q")
    a = Path("one.py")
    a.write_text("class C:\n    def name(self): return 1\n")
    git("add", ".")
    git("commit", "-qm", "initial")
    git("mv", "one.py", "two.py")
    b = Path("two.py")
    b.write_text("class C:\n    def name(self): return 2\n")
    assert "C.name" in view(capsysbinary, "--worktree")
    assert "moved" in view(capsysbinary, "--staged")
    git("commit", "-qam", "move")
    assert "added" in view(capsysbinary, "--ref", "HEAD~1")
    for ref in ("HEAD", "HEAD~1..HEAD"):
        result = view(capsysbinary, "--ref", ref)
        assert "moved" in result and "C.name" in result
    b.write_text("def bad(")
    assert "skipped" in view(capsysbinary, "--worktree")
    with pytest.raises(SystemExit):
        main(["--functions", "--json"])


def test_rename_decorator_and_module_value(tmp_path, capsysbinary):
    a, b = tmp_path / "a.py", tmp_path / "b.py"
    a.write_text("USE = True\ndef run(): return 1\n@cache\ndef total(): return 2\n")
    b.write_text("USE = False\ndef walk(): return 1\ndef total(): return 2\n")
    out = view(capsysbinary, str(a), str(b))
    assert "possible rename  def run → walk" in out
    assert "decorators  def total" in out and "signature" not in out
    assert "edited  value USE" in out
