"""Tests for the safe interactive ``rn`` rename helper."""

import test_support  # noqa: F401  # sets up sys.path for xonsh lib modules

import io
import os

import pytest

from wes_rename import (  # noqa: E402
    _editor_command,
    _launch_editor,
    absolutize,
    rename_file,
    renamed_target,
    rn,
)


def invoke(args, *, cwd=None):
    """Invoke ``rn`` capturing stdout/stderr and preserving cwd."""
    out = io.StringIO()
    err = io.StringIO()
    old_cwd = os.getcwd()
    if cwd:
        os.chdir(cwd)
    try:
        rc = rn(args, stdout=out, stderr=err)
    finally:
        os.chdir(old_cwd)
    return rc, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------- absolutize


def test_absolutize_makes_relative_paths_absolute(tmp_path):
    result = absolutize("foo.txt", base=tmp_path)
    assert result == tmp_path / "foo.txt"
    assert result.is_absolute()


def test_absolutize_expands_tilde_and_vars(tmp_path, monkeypatch):
    monkeypatch.setenv("WES_TEST_DIR", str(tmp_path))
    result = absolutize("$WES_TEST_DIR/foo", base=tmp_path)
    assert result == tmp_path / "foo"


def test_absolutize_keeps_absolute_paths(tmp_path):
    target = tmp_path / "bar"
    assert absolutize(str(target)) == target


# ---------------------------------------------------------------- renamed_target


def test_renamed_target_resolves_relative_to_source_parent(tmp_path):
    source = tmp_path / "old.txt"
    source.touch()
    target = renamed_target(source, "new.txt")
    assert target == tmp_path / "new.txt"


def test_renamed_target_refuses_missing_source(tmp_path):
    source = tmp_path / "missing.txt"
    with pytest.raises(ValueError) as exc:
        renamed_target(source, "new.txt")
    assert "source does not exist" in str(exc.value)


def test_renamed_target_refuses_overwrite(tmp_path):
    source = tmp_path / "old.txt"
    source.touch()
    target = tmp_path / "new.txt"
    target.touch()
    with pytest.raises(ValueError) as exc:
        renamed_target(source, target)
    assert "target already exists" in str(exc.value)


def test_renamed_target_allows_overwrite_with_force(tmp_path):
    source = tmp_path / "old.txt"
    source.touch()
    target = tmp_path / "new.txt"
    target.touch()
    result = renamed_target(source, target, force=True)
    assert result == target


def test_renamed_target_refuses_noop(tmp_path):
    source = tmp_path / "old.txt"
    source.touch()
    with pytest.raises(ValueError) as exc:
        renamed_target(source, source)
    assert "same as source" in str(exc.value)


# ---------------------------------------------------------------- rename_file


def test_rename_file_simple(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    target = tmp_path / "new.txt"
    result = rename_file(source, target)
    assert result == target
    assert not source.exists()
    assert target.read_text() == "hello"


def test_rename_file_creates_parent_directories(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    target = tmp_path / "a" / "b" / "c" / "new.txt"
    result = rename_file(source, target)
    assert result == target
    assert target.exists()
    assert target.parent == tmp_path / "a" / "b" / "c"


def test_rename_file_does_not_clobber(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    target = tmp_path / "new.txt"
    target.write_text("existing")
    with pytest.raises(ValueError):
        rename_file(source, target)
    assert source.exists()
    assert target.read_text() == "existing"


def test_rename_file_force_overwrites(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    target = tmp_path / "new.txt"
    target.write_text("existing")
    result = rename_file(source, target, force=True)
    assert result == target
    assert not source.exists()
    assert target.read_text() == "hello"


def test_rename_directory(tmp_path):
    source = tmp_path / "old_dir"
    source.mkdir()
    (source / "file.txt").write_text("data")
    target = tmp_path / "new_dir"
    result = rename_file(source, target)
    assert result == target
    assert not source.exists()
    assert (target / "file.txt").read_text() == "data"


def test_rename_directory_into_new_parent(tmp_path):
    source = tmp_path / "old_dir"
    source.mkdir()
    (source / "file.txt").write_text("data")
    target = tmp_path / "nested" / "new_dir"
    result = rename_file(source, target)
    assert result == target
    assert (target / "file.txt").read_text() == "data"


# ---------------------------------------------------------------- rn alias


def test_rn_non_interactive(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    rc, out, err = invoke([str(source), str(tmp_path / "new.txt")])
    assert rc == 0
    assert "source:" in out
    assert "renamed to:" in out
    assert (tmp_path / "new.txt").read_text() == "hello"


def test_rn_direct_usage_requires_args(tmp_path):
    rc, out, err = invoke([])
    assert rc == 2
    assert "usage:" in err


def test_rn_missing_source(tmp_path):
    rc, out, err = invoke([str(tmp_path / "missing.txt"), str(tmp_path / "x.txt")])
    assert rc == 1
    assert "source does not exist" in err


def test_rn_target_exists_refuses(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    target = tmp_path / "new.txt"
    target.write_text("existing")
    rc, out, err = invoke([str(source), str(target)])
    assert rc == 1
    assert "target already exists" in err
    assert source.read_text() == "hello"


def test_rn_force_overwrites(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    target = tmp_path / "new.txt"
    target.write_text("existing")
    rc, out, err = invoke(["--force", str(source), str(target)])
    assert rc == 0
    assert target.read_text() == "hello"


def test_rn_relative_target_stays_next_to_source(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    rc, out, err = invoke([str(source), "renamed.txt"])
    assert rc == 0
    assert (tmp_path / "renamed.txt").read_text() == "hello"


def test_rn_creates_nested_target_parents(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    rc, out, err = invoke([str(source), str(tmp_path / "deep" / "nested" / "new.txt")])
    assert rc == 0
    assert (tmp_path / "deep" / "nested" / "new.txt").read_text() == "hello"


def test_rn_relative_source_resolves_against_cwd(tmp_path):
    source = tmp_path / "old.txt"
    source.write_text("hello")
    rc, out, err = invoke(
        ["old.txt", str(tmp_path / "new.txt")],
        cwd=tmp_path,
    )
    assert rc == 0
    assert (tmp_path / "new.txt").read_text() == "hello"


# ------------------------------------------------------------- interactive path


def test_rn_interactive_uses_editor_monkeypatched(tmp_path, monkeypatch):
    """If no target arg is given, rn opens an editor pre-filled with the source.

    We monkeypatch ``_launch_editor`` so the editor merely rewrites the temp
    file to the intended new absolute path, simulating a user editing the path
    and saving.
    """
    source = tmp_path / "old.txt"
    source.write_text("hello")
    intended = tmp_path / "edited.txt"

    def fake_editor(path, editor=None, **kwargs):
        path.write_text(str(intended) + "\n")
        return 0

    monkeypatch.setattr("wes_rename._launch_editor", fake_editor)
    rc, out, err = invoke([str(source)])
    assert rc == 0
    assert "source:" in out
    assert "target:" in out
    assert intended.read_text() == "hello"


def test_rn_interactive_empty_edit_is_aborted(tmp_path, monkeypatch):
    source = tmp_path / "old.txt"
    source.write_text("hello")

    def fake_editor(path, editor=None, **kwargs):
        path.write_text("\n")
        return 0

    monkeypatch.setattr("wes_rename._launch_editor", fake_editor)
    rc, out, err = invoke([str(source)])
    assert rc == 1
    assert "no new path entered" in err
    assert source.exists()


def test_rn_interactive_editor_failure_is_aborted(tmp_path, monkeypatch):
    source = tmp_path / "old.txt"
    source.write_text("hello")

    def fake_editor(path, editor=None, **kwargs):
        return 1

    monkeypatch.setattr("wes_rename._launch_editor", fake_editor)
    rc, out, err = invoke([str(source)])
    assert rc == 1
    assert "editor exited with status" in err
    assert source.exists()


def test_rn_interactive_keeps_path_during_rename(tmp_path, monkeypatch):
    """Editing only the filename part renames next to the source."""
    source = tmp_path / "old.txt"
    source.write_text("hello")

    def fake_editor(path, editor=None, **kwargs):
        # User changed only the basename, preserving the directory.
        path.write_text(str(tmp_path / "renamed.txt") + "\n")
        return 0

    monkeypatch.setattr("wes_rename._launch_editor", fake_editor)
    rc, out, err = invoke([str(source)])
    assert rc == 0
    assert (tmp_path / "renamed.txt").read_text() == "hello"


# ------------------------------------------------------------- help / editor


def test_rn_help_prints_usage():
    rc, out, err = invoke(["--help"])
    assert rc == 0
    assert "usage: rn" in out


def test_editor_command_split_handles_simple_quotes():
    assert _editor_command("nvim") == ["nvim"]
    assert _editor_command("code --wait") == ["code", "--wait"]


def test_launch_editor_inserts_startinsert_for_nvim(tmp_path, monkeypatch):
    """nvim/vim get +startinsert so the pre-filled path is immediately editable."""
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        import subprocess

        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr("wes_rename.subprocess.run", fake_run)
    rc = _launch_editor(tmp_path / "x.txt", editor="nvim")
    assert rc == 0
    assert "+startinsert" in calls[0]


def test_launch_editor_does_not_insert_startinsert_for_other_editor(
    tmp_path, monkeypatch
):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        import subprocess

        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr("wes_rename.subprocess.run", fake_run)
    rc = _launch_editor(tmp_path / "x.txt", editor="code")
    assert rc == 0
    assert "+startinsert" not in calls[0]
