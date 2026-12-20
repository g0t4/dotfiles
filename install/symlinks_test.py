from pathlib import Path
import subprocess

import pytest

import symlinks


@pytest.mark.parametrize("is_directory", [False, True])
def test_check_and_apply_are_idempotent(tmp_path, is_directory):
    source = tmp_path / "source"
    if is_directory:
        source.mkdir()
    else:
        source.touch()
    destination = tmp_path / "nested" / "destination"
    link = symlinks.DesiredLink(destination, source, target_is_directory=is_directory)

    assert not symlinks.reconcile_link(link, check=True)
    assert not destination.parent.exists()
    assert symlinks.reconcile_link(link, check=False)
    assert destination.is_symlink()
    assert destination.resolve() == source.resolve()
    assert symlinks.reconcile_link(link, check=True)
    assert symlinks.reconcile_link(link, check=False)


@pytest.mark.parametrize("conflict", ["file", "directory", "wrong link", "broken link"])
def test_apply_preserves_conflicting_destinations(tmp_path, conflict):
    source = tmp_path / "source"
    source.touch()
    destination = tmp_path / "destination"
    other = tmp_path / "other"
    if conflict == "file":
        destination.write_text("keep")
    elif conflict == "directory":
        destination.mkdir()
    else:
        if conflict == "wrong link":
            other.touch()
        destination.symlink_to(other)

    link = symlinks.DesiredLink(destination, source, target_is_directory=False)
    assert not symlinks.reconcile_link(link, check=False)
    if conflict == "file":
        assert destination.read_text() == "keep"
    elif conflict == "directory":
        assert destination.is_dir()
    else:
        assert destination.readlink() == other


@pytest.mark.parametrize("source_kind", ["missing", "directory"])
def test_apply_rejects_invalid_source(tmp_path, source_kind):
    source = tmp_path / "source"
    if source_kind == "directory":
        source.mkdir()
    destination = tmp_path / "destination"
    link = symlinks.DesiredLink(destination, source, target_is_directory=False)

    assert not symlinks.reconcile_link(link, check=False)
    assert not destination.is_symlink()


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_declared_links_match_source_types_and_platform(tmp_path, monkeypatch, platform):
    repo = Path(symlinks.__file__).resolve().parents[1]
    home = tmp_path / "home"
    (home / ".config/fish").mkdir(parents=True)
    (home / ".ipython").mkdir()
    (home / "Library/Application Support/iTerm2").mkdir(parents=True)
    monkeypatch.setattr(symlinks.sys, "platform", platform)
    monkeypatch.setattr(symlinks.shutil, "which", lambda command: command)
    links = symlinks.desired_links(repo, home)
    destinations = {link.destination.relative_to(home) for link in links}
    assert len(destinations) == len(links)
    assert (Path(".gitconfig") in destinations) == (platform == "linux")
    assert (Path("Library/Application Support/iTerm2/Scripts") in destinations) == (platform == "darwin")
    for link in links:
        if link.target_is_directory:
            assert link.source.is_dir(), link
        else:
            assert link.source.is_file(), link


def test_bootstrap_is_only_needed_for_missing_checkout(tmp_path, monkeypatch):
    repo = tmp_path / "dotfiles"
    repo.mkdir()
    commands = []

    def run(command, *, check):
        assert check
        commands.append(command)
        (tmp_path / "ask-openai.nvim").mkdir()
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(symlinks.subprocess, "run", run)
    assert symlinks.bootstrap_checkout(tmp_path / "ask-openai.nvim")
    assert symlinks.bootstrap_checkout(tmp_path / "ask-openai.nvim")
    assert len(commands) == 1
    assert commands[0][:3] == ["git", "clone", "--quiet"]


def test_hushlogin_check_never_creates_and_apply_keeps_existing_file(tmp_path):
    path = tmp_path / ".hushlogin"
    assert not symlinks.reconcile_hushlogin(path, check=True)
    assert not path.exists()
    assert symlinks.reconcile_hushlogin(path, check=False)
    path.write_text("keep")
    before = path.stat().st_mtime_ns
    assert symlinks.reconcile_hushlogin(path, check=False)
    assert path.read_text() == "keep"
    assert path.stat().st_mtime_ns == before


def test_missing_observer_checkout_reports_failure_without_running_uv(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("unexpected uv invocation")

    monkeypatch.setattr(symlinks.subprocess, "run", unexpected)
    assert not symlinks.reconcile_trace_observer(tmp_path / "ask_traces", check=True)
    assert not symlinks.reconcile_trace_observer(tmp_path / "ask_traces", check=False)


def test_optional_knowledge_links(tmp_path, monkeypatch):
    home = tmp_path / "home"
    sync = tmp_path / "Dropbox with spaces/Sync"
    knowledge = sync.parent / "Private/Knowledge"
    welcome = knowledge / "welcome.md"
    monkeypatch.setattr(symlinks.shutil, "which", lambda command: None)
    monkeypatch.delenv("dropbox_sync_dir", raising=False)

    def links():
        return [link for link in symlinks.desired_links(tmp_path / "dotfiles", home)
                if link.destination in (home / "knowledge", home / ".agents/AGENTS.md", home / ".gemini/GEMINI.md")]

    assert links() == []
    monkeypatch.setenv("dropbox_sync_dir", str(sync))
    assert links() == []
    knowledge.mkdir(parents=True)
    assert [link.destination for link in links()] == [home / "knowledge"]
    welcome.write_text("Welcome")
    assert len(links()) == 2
    monkeypatch.setattr(symlinks.shutil, "which", lambda command: command if command == "gemini" else None)
    assert len(links()) == 3
    assert all(not symlinks.reconcile_link(link, check=True) for link in links())
    assert not home.exists()
    for link in links():
        assert symlinks.reconcile_link(link, check=False)
        assert symlinks.reconcile_link(link, check=True)
    assert (home / "knowledge").samefile(knowledge)
    assert (home / ".agents/AGENTS.md").samefile(welcome)
    gemini = home / ".gemini/GEMINI.md"
    assert gemini.samefile(welcome)
    gemini.unlink()
    gemini.write_text("personal")
    assert len(links()) == 2
    assert gemini.read_text() == "personal"


@pytest.mark.parametrize("legacy", [False, True])
def test_private_skills_install_and_migrate_only_known_link(tmp_path, monkeypatch, legacy):
    home = tmp_path / "home"
    repo = tmp_path / "dotfiles"
    dest = home / ".agents/skills"
    dest.parent.mkdir(parents=True)
    previous = tmp_path / "ask-openai.nvim/.agents/global/skills"
    if legacy:
        dest.symlink_to(previous)
    monkeypatch.setenv("dropbox_sync_dir", str(tmp_path / "Sync"))

    def skills_links():
        return [link for link in symlinks.desired_links(repo, home) if link.destination == dest]

    assert skills_links() == []
    private = tmp_path / "Private/Knowledge/skills"
    private.mkdir(parents=True)
    [link] = skills_links()
    assert not symlinks.reconcile_link(link, check=True)
    assert dest.is_symlink() == legacy
    if legacy:
        assert dest.readlink() == previous
    assert symlinks.reconcile_link(link, check=False)
    assert dest.samefile(private)
    assert symlinks.reconcile_link(link, check=True)
    dest.unlink()
    dest.symlink_to(tmp_path)
    assert not symlinks.reconcile_link(link, check=False)
    assert dest.samefile(tmp_path)
