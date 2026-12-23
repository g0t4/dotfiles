import runpy
import subprocess
from pathlib import Path


git_tail = runpy.run_path(str(Path(__file__).with_name("git-tail")))


def test_diff_renderer_cycle_skips_unavailable_tools():
    cycle = git_tail["next_renderer"]
    installed = dict.fromkeys(("wes-diff", "delta", "icdiff"))
    assert [cycle(installed, name) for name in installed] == ["delta", "icdiff", "wes-diff"]
    assert cycle({"wes-diff": "wes-diff", "icdiff": "icdiff"}, "wes-diff") == "icdiff"


def test_python_diff_driver_preserves_repo_and_global_attributes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    global_attrs = tmp_path / "global-attributes"
    global_attrs.write_text("*.md diff=markdown")
    git = ["git", "-C", str(repo), "-c", "core.attributesFile=../global-attributes",
           "-c", "user.name=Test", "-c", "user.email=test@example.com"]

    def run(command, *args):
        return subprocess.check_output([*command, *args], text=True)

    run(git, "init", "-q")
    (repo / ".gitattributes").write_text("generated.py -diff\n")
    source = repo / "example.py"
    source.write_text("class Example:\n    def first(self):\n        return 1\n\n"
                      "    def second(self):\n        return 2\n\n"
                      "    def third(self):\n        return 3\n")
    run(git, "add", ".")
    run(git, "-c", "commit.gpgsign=false", "commit", "-qm", "Add example")
    source.write_text(source.read_text().replace("return 2", "return 20"))

    python_git = git_tail["python_diff_git"](git, repo, tmp_path)
    assert run(python_git, "check-attr", "diff", "--", "example.py", "generated.py", "notes.md").splitlines() == [
        "example.py: diff: python", "generated.py: diff: unset", "notes.md: diff: markdown",
    ]
    assert run(git, "check-attr", "diff", "--", "example.py") == "example.py: diff: unspecified\n"
    default_patch = run(git, "diff", "--no-color", "-W", "--", "example.py")
    python_patch = run(python_git, "diff", "--no-color", "-W", "--", "example.py")
    assert "\n class Example:" in default_patch
    assert "\n     def second(self):" in python_patch
    assert "\n class Example:" not in python_patch
    assert global_attrs.read_text() == "*.md diff=markdown"


def test_outgoing_after_rebase(tmp_path):
    git = ["git", "-C", str(tmp_path), "-c", "user.name=Test", "-c", "user.email=test@example.com"]

    def run(*args):
        return subprocess.check_output([*git, *args], text=True).strip()

    def commit(name):
        (tmp_path / name).write_text(name + "\n")
        run("add", name)
        run("commit", "-qm", name)
        return run("rev-parse", "HEAD")

    run("init", "-qb", "main")
    base = commit("base")
    pushed = commit("pushed")
    commit("selected")
    before = commit("latest")
    run("branch", "old-main")
    run("switch", "-qc", "new-base", base)
    new_base = commit("new-base")
    run("switch", "-q", "main")
    run("rebase", "new-base")
    tip = run("rev-parse", "HEAD")
    updated_selection = run("rev-parse", "HEAD^")

    queue = git_tail["outgoing"](git, tip, pushed)
    assert queue == [new_base, updated_selection, tip]
    assert git_tail["outgoing"](git, tip, tip) == []
    run("update-ref", "refs/remotes/origin/main", tip)
    commit("later")
    rebase = git_tail["latest_rebase"](git, "refs/heads/main")
    assert rebase == {
        "before": before,
        "after": tip,
        "old_range": f"{base}..{before}",
        "new_range": f"{new_base}..{tip}",
    }
    comparison = run("range-diff", rebase["old_range"], rebase["new_range"])
    assert "pushed" in comparison
    assert "later" not in comparison


def test_push_starts_before_remote_hook_finishes(tmp_path):
    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-qb", "main", str(repo)], check=True)
    git = ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.com",
           "-c", "commit.gpgsign=false", "-c", "push.default=simple"]

    def run(*args):
        return subprocess.check_output([*git, *args], text=True).strip()

    run("commit", "--allow-empty", "-qm", "base")
    run("remote", "add", "origin", str(remote))
    run("push", "-qu", "origin", "main")
    run("commit", "--allow-empty", "-qm", "first")
    first = run("rev-parse", "HEAD")
    run("commit", "--allow-empty", "-qm", "next")

    subprocess.run(["git", "-C", str(remote), "config", "core.hooksPath", "hooks"], check=True)
    hook = remote / "hooks/pre-receive"
    hook.write_text("#!/bin/sh\nfor attempt in 1 2 3 4 5; do\n"
                    "  test -f release && break\n  sleep 1\ndone\necho rejected >&2\nexit 1\n")
    hook.chmod(0o755)
    with (tmp_path / "confirmation").open("w+b") as confirmation:
        confirmation.write(b"y")
        confirmation.seek(0)
        process, output = git_tail["push_oldest"](git, "refs/heads/main", first, confirmation.fileno())

    with output:
        try:
            assert process.poll() is None
        finally:
            (remote / "release").touch()
            try:
                status = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise
        assert status != 0
        output.seek(0)
        assert b"rejected" in output.read()
    assert run("rev-parse", "origin/main") == run("rev-parse", "HEAD~2")


def test_wes_focus_flags_for_unified_and_column_views(monkeypatch):
    commands = []

    def capture(command, **kwargs):
        commands.append(command)
        return kwargs["input"]

    monkeypatch.setattr(subprocess, "check_output", capture)
    for columns in (False, True):
        for mode, expected in [(None, []), ("shared", ["--dim-changed"]),
                               ("edits", ["--dim-context", "--dim-unchanged"])]:
            git_tail["render_patch"]("wes-diff", "wes-diff", ".", b"patch", 100, columns, True, mode)
            assert [flag for flag in commands[-1] if flag.startswith("--dim-")] == expected


def test_syntax_applies_to_grouped_patches_and_respects_word_toggle(monkeypatch):
    commands = []

    def capture(command, **kwargs):
        commands.append(command)
        return kwargs["input"]

    monkeypatch.setattr(subprocess, "check_output", capture)
    for columns in (False, True):
        regions = (b"", [("one", b"patch"), ("two", b"second")])
        git_tail["render_regions"]("wes-diff", "wes-diff", ".", regions, 100, columns,
                                   word_diff=False, emphasis="shared", syntax=True)
    assert len(commands) == 4
    for command in commands:
        assert {"--syntax", "--dim-changed", "--no-word-diff"} <= set(command)


def test_annotated_syntax_uses_wes_terminal_defaults(monkeypatch):
    from wes.diff import side_by_side

    monkeypatch.setattr(subprocess, "check_output", lambda *args, **kwargs: b"patch")
    monkeypatch.setattr(side_by_side, "render_side_by_side", lambda patch, **kwargs: kwargs)
    for emphasis in (None, "shared", "edits"):
        style = git_tail["render"](["git"], ".", "wes-diff", "wes-diff", "HEAD", 100,
                                   side_by_side=True, files_only=False, function_context=False,
                                   word_diff=True, annotations=["note"], emphasis=emphasis, syntax=True)
        assert style["syntax"] and style["changed_bg"]
        assert style["annotations"] == ["note"]
        assert style["dim_changed"] == (emphasis == "shared")
        assert style["dim_unchanged"] == style["dim_context"] == (emphasis != "shared")


def test_keymap_only_lists_available_review_actions():
    basic = b"\n".join(git_tail["keymap"](False, False))
    full = b"\n".join(git_tail["keymap"](True, True))
    assert b"Toggle Wes syntax" in basic
    for action in (b"Dismiss current queue", b"Rerun sensitive review"):
        assert action in full and action not in basic
