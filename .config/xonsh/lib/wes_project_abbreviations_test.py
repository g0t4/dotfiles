"""Exercise the real worker with explicit barriers instead of timing sleeps."""

import json
from pathlib import Path
import subprocess
from threading import Event, current_thread, main_thread

import pytest

from wes_abbreviations import Abbreviation, AbbreviationContext, AbbreviationRegistry
from wes_project_abbreviations import ProjectAbbreviations, discover
from wes_xonsh_abbreviations import abbreviation_completion_candidates


def project(path, *names):
    path.mkdir(exist_ok=True)
    (path / "package.json").write_text(
        json.dumps({"scripts": dict.fromkeys(names, "echo ok")})
    )
    return path


def commands(registry):
    return {entry.trigger: entry.replacement for entry in registry.abbreviations}


@pytest.fixture
def manager():
    auto = ProjectAbbreviations(AbbreviationRegistry())
    yield auto
    auto.shutdown()


def test_direct_switch_then_leave(manager, tmp_path):
    a = project(tmp_path / "a", "one")
    b = project(tmp_path / "b", "two")
    child = a / "src"
    child.mkdir()
    manager.update(child).result(3)
    assert commands(manager.registry) == {"run_one": "npm run one"}
    assert manager.registry.project[0].source_file == str(a / "package.json")
    manager.update(b).result(3)
    assert commands(manager.registry) == {"run_two": "npm run two"}
    manager.update(tmp_path).result(3)
    assert commands(manager.registry) == {}


def test_manual_entries_survive_and_win(manager, tmp_path):
    registry = manager.registry
    manual = registry.add(Abbreviation("run_build", "custom"))
    manager.update(project(tmp_path, "build")).result(3)
    ctx = AbbreviationContext("run_build", 9, 0, 9, "run_build", command_position=True)
    assert registry.expand(ctx)[1] is manual
    registry.remove(manual)
    assert registry.expand(ctx)[0].text == "npm run build"
    assert abbreviation_completion_candidates(registry, ctx) == [
        ("run_build", "npm run build")
    ]
    registry.add(manual)
    manager.flush()
    assert registry.abbreviations == [manual]


@pytest.mark.parametrize("action", ["leave", "flush", "return"])
def test_old_read_cannot_publish_after_invalidation(
    manager, tmp_path, monkeypatch, action
):
    a = project(tmp_path / "a", "old")
    entered, release = Event(), Event()
    next_started, finish = Event(), Event()
    read = Path.read_text

    def paused_read(path, *args, **kwargs):
        text = read(path, *args, **kwargs)
        if path == a / "package.json":
            if not entered.is_set():
                entered.set()
                release.wait(5)
            else:
                next_started.set()
                finish.wait(5)
        return text

    monkeypatch.setattr(Path, "read_text", paused_read)
    try:
        first = manager.update(a)
        assert entered.wait(3)
        if action == "flush":
            manager.flush()
        else:
            second = manager.update(tmp_path)
            if action == "return":
                project(a, "new-name")
                latest = manager.update(a)
                assert second.cancelled()
        release.set()
        first.result(3)
        if action == "return":
            # Same path again. Inspect the registry BEFORE the newest read finishes.
            assert next_started.wait(3)
            assert manager.registry.project == ()
            finish.set()
            latest.result(3)
            assert commands(manager.registry) == {"run_new-name": "npm run new-name"}
        else:
            if action == "leave":
                second.result(3)
            assert manager.registry.project == ()
    finally:
        release.set()
        finish.set()


def test_cached_restore_before_discovery_and_no_reread(manager, tmp_path, monkeypatch):
    a = project(tmp_path / "a", "build")
    reads = []
    checks = []
    read, is_file = Path.read_text, Path.is_file
    entered, release = Event(), Event()

    def count_read(path, *args, **kwargs):
        reads.append((path, current_thread()))
        return read(path, *args, **kwargs)

    def check(path):
        checks.append(current_thread())
        if path == a / "package.json" and len(reads) == 1:
            entered.set()
            release.wait(5)
        return is_file(path)

    monkeypatch.setattr(Path, "read_text", count_read)
    monkeypatch.setattr(Path, "is_file", check)
    manager.update(a).result(3)
    cached = manager.registry.project
    manager.update(tmp_path).result(3)
    try:
        pending = manager.update(a)
        assert entered.wait(3)
        assert manager.registry.project is cached
    finally:
        release.set()
    pending.result(3)
    assert len(reads) == 1
    assert reads[0][1] != main_thread()
    assert main_thread() not in checks
    manager.flush()
    manager.update(a).result(3)
    assert len(reads) == 2


def test_edits_and_deletion_on_revisit(manager, tmp_path):
    manager.update(project(tmp_path, "one")).result(3)
    manager.update(project(tmp_path, "two-more")).result(3)
    assert commands(manager.registry) == {"run_two-more": "npm run two-more"}
    (tmp_path / "package.json").unlink()
    manager.update(tmp_path).result(3)
    assert manager.registry.project == ()


@pytest.mark.parametrize(
    "content", ["{bad", "null", '{"scripts": null}', '{"scripts": ["build"]}']
)
def test_bad_manifest(content, tmp_path):
    (tmp_path / "package.json").write_text(content)
    assert discover(tmp_path) == ()


def test_only_literal_script_names(manager, tmp_path):
    manager.update(
        project(tmp_path, "test:unit", "--help", "x;echo", "x y", "$(pwd)")
    ).result(3)
    assert commands(manager.registry) == {"run_test:unit": "npm run test:unit"}


def test_xonsh_startup_cd_flush_refresh(tmp_path):
    a = project(tmp_path / "a", "one")
    b = project(tmp_path / "b", "two")
    lib = Path(__file__).resolve().parent
    loader = lib.parent / "rc.d/project-abbreviations.py"
    show = "print([a.trigger for a in _wes_project_abbreviations.registry.project])"
    wait = "_wes_project_abbreviations.pending.result(3)"
    command = "; ".join(
        [
            "import sys",
            f"sys.path.insert(0, {str(lib)!r})",
            f"source {loader}",
            wait,
            show,
            f"cd {b}",
            wait,
            show,
            "project-abbr flush",
            show,
            "project-abbr refresh",
            show,
        ]
    )
    result = subprocess.run(
        ["xonsh", "--no-rc", "-c", command],
        cwd=a,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "['run_one']",
        "['run_two']",
        "[]",
        "['run_two']",
    ]
