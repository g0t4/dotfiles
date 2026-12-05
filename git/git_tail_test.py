import runpy
import subprocess
from pathlib import Path


git_tail = runpy.run_path(str(Path(__file__).with_name("git-tail")))


def test_diff_renderer_cycle_skips_unavailable_tools():
    cycle = git_tail["next_renderer"]
    installed = dict.fromkeys(("wes-diff", "delta", "icdiff"))
    assert [cycle(installed, name) for name in installed] == ["delta", "icdiff", "wes-diff"]
    assert cycle({"wes-diff": "wes-diff", "icdiff": "icdiff"}, "wes-diff") == "icdiff"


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
