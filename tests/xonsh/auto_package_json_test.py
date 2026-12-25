"""Tests for auto package.json run_<script> abbreviation registration."""

import json
import time

import test_support  # load first
from wes_abbreviations import AbbreviationRegistry  # noqa: E402
from wes_local_config import (  # noqa: E402
    AutoPackageJsonAbbreviations,
    find_package_json,
    read_package_scripts,
)


def wait_for(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def make_project(tmp_path, scripts):
    project = tmp_path / "project"
    project.mkdir()
    (project / "package.json").write_text(
        json.dumps({"scripts": {name: f"echo {name}" for name in scripts}})
    )
    return project


def triggers(registry):
    return {
        a.trigger
        for a in registry.abbreviations
        if isinstance(a.trigger, str) and a.trigger.startswith("run_")
    }


def test_find_package_json_walks_upward(tmp_path):
    project = make_project(tmp_path, ["build"])
    child = project / "src" / "deep"
    child.mkdir(parents=True)
    assert find_package_json(child) == project / "package.json"
    assert find_package_json(tmp_path) is None


def test_read_package_scripts_tolerates_bad_json(tmp_path):
    bad = tmp_path / "package.json"
    bad.write_text("{not json")
    assert read_package_scripts(bad) == {}


def test_update_registers_then_unregisters_on_leave(tmp_path):
    project = make_project(tmp_path, ["build", "test", "watch"])
    registry = AbbreviationRegistry()
    auto = AutoPackageJsonAbbreviations(registry)
    try:
        auto.update(project)
        assert wait_for(lambda: triggers(registry) == {"run_build", "run_test", "run_watch"})
        assert auto.active_path == project / "package.json"

        auto.update(tmp_path)
        assert triggers(registry) == set()
        assert auto.active_path is None
    finally:
        auto.shutdown()


def test_revisiting_cached_scope_restores_synchronously(tmp_path):
    project = make_project(tmp_path, ["build"])
    registry = AbbreviationRegistry()
    auto = AutoPackageJsonAbbreviations(registry)
    try:
        auto.update(project)
        assert wait_for(lambda: triggers(registry) == {"run_build"})

        auto.update(tmp_path)
        assert triggers(registry) == set()

        # Cached scope restores synchronously (no background wait needed).
        auto.update(project)
        assert triggers(registry) == {"run_build"}
    finally:
        auto.shutdown()


def test_leaving_scope_before_registration_completes_is_a_noop(tmp_path):
    project = make_project(tmp_path, ["build"])
    registry = AbbreviationRegistry()
    auto = AutoPackageJsonAbbreviations(registry)
    try:
        real_find = auto._find
        entered = False

        def slow_find(start):
            nonlocal entered
            result = real_find(start)
            entered = True
            time.sleep(0.2)
            return result

        auto._find = slow_find
        auto.update(project)  # queues the slow background registration
        auto._find = real_find
        auto.update(tmp_path)  # user left the scope while it was pending
        time.sleep(0.4)
        assert triggers(registry) == set()
        assert auto.active_path is None
    finally:
        auto.shutdown()


def test_missing_or_invalid_package_json_registers_nothing(tmp_path):
    project = make_project(tmp_path, ["build"])
    (project / "package.json").write_text("{not json")
    registry = AbbreviationRegistry()
    auto = AutoPackageJsonAbbreviations(registry)
    try:
        auto.update(project)
        assert wait_for(lambda: auto.active_path == project / "package.json")
        assert triggers(registry) == set()
    finally:
        auto.shutdown()
