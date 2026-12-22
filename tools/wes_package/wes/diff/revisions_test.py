import subprocess

import pytest

from wes.diff.__main__ import main


@pytest.fixture
def history(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", *args]).strip()

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    git("config", "commit.gpgsign", "false")
    for label, content in (("initial", "base"), ("intermediate", "temporary"), ("final", "result")):
        (tmp_path / "sample.txt").write_text(content + "\n")
        git("add", "sample.txt")
        git("commit", "-qm", label)
    git("tag", "start", "HEAD~2")
    git("tag", "-a", "--no-sign", "-m", "review", "review")
    (tmp_path / "sample.txt").write_text("uncommitted\n")
    return git


def test_range_shows_granular_changes_then_net_diff(history, capsysbinary):
    assert main(["--ref", "start..review", "--color", "never"]) == 0
    output = capsysbinary.readouterr().out
    commits, net = output.split("━━ NET DIFF start..review ━━\n".encode())
    assert commits.index(b" intermediate ===") < commits.index(b" final ===")
    assert b"-base\n+temporary\n" in commits
    assert b"-temporary\n+result\n" in commits
    assert b"-base\n+result\n" in net
    assert b"temporary" not in net and b"uncommitted" not in output

    assert main(["--ref", "start..review", "--view", "net", "--color", "never"]) == 0
    assert capsysbinary.readouterr().out == "━━ NET DIFF start..review ━━\n".encode() + net
    assert main(["--ref", "start..review", "--view", "commits", "--color", "never"]) == 0
    assert capsysbinary.readouterr().out.rstrip() == commits.rstrip()


def test_compare_ref_uses_replay_rendering_for_a_root_commit_sha(history, monkeypatch, capsysbinary):
    from wes.diff import comparison

    renders = []

    def render(patch, **options):
        renders.append((patch, options))
        return b"comparison output\n"

    monkeypatch.setattr(comparison, "render_comparison", render)
    sha = history("rev-parse", "start").decode()
    assert main(["--compare-ref", sha, "--width", "100", "--color", "never", "--no-word-diff"]) == 0
    assert b" initial ===\ncomparison output\n" in capsysbinary.readouterr().out
    assert len(renders) == 1
    patch, options = renders[0]
    assert b"--- /dev/null\n+++ b/sample.txt\n" in patch and patch.endswith(b"+base\n")
    assert options == {"width": 100, "colored": False, "word_diff": False}


def test_range_with_no_changes_and_invalid_revisions(history, capsysbinary):
    assert main(["--ref", "HEAD..HEAD"]) == 0
    assert capsysbinary.readouterr().out.count(b"No changes.") == 2
    assert main(["--ref", "missing-ref"]) == 2
    assert capsysbinary.readouterr().err.startswith(b"wes-diff:")
    assert main(["--ref", "start...HEAD"]) == 2
    assert b"two-dot range" in capsysbinary.readouterr().err


def test_merge_patch_uses_first_parent(history, capsysbinary):
    history("restore", "sample.txt")
    history("switch", "-qc", "topic", "start")
    with open("topic.txt", "w") as source:
        source.write("topic change\n")
    history("add", "topic.txt")
    history("commit", "-qm", "topic")
    history("switch", "-qc", "integration", "review")
    history("merge", "--no-edit", "--no-ff", "topic")

    assert main(["--ref", "HEAD", "--color", "never"]) == 0
    output = capsysbinary.readouterr().out
    assert b"+++ b/topic.txt\n" in output and b"+topic change\n" in output
    assert b"sample.txt" not in output


def test_ref_paths_scope_patches_without_selecting_commits(history, capsysbinary):
    with open("other.txt", "w") as path:
        path.write("other change\n")
    history("add", "other.txt")
    history("commit", "-qm", "other commit")

    assert main(["-y", "--color", "never", "--ref", "HEAD", "sample.txt"]) == 0
    single = capsysbinary.readouterr().out
    assert b" other commit ===\nNo changes.\n" in single

    assert main(["--ref", "start..HEAD", "sample.txt", "missing.txt", "also-missing.txt",
                 "--color", "never"]) == 0
    output = capsysbinary.readouterr().out
    commits, net = output.split("━━ NET DIFF start..HEAD ━━\n".encode())
    assert b"+temporary\n" in commits and b"+result\n" in commits
    assert b" other commit ===\nNo changes.\n" in commits
    assert b"-base\n+result\n" in net
    assert b"other.txt" not in output


def test_net_heading_is_bold_in_color_output(history, capsysbinary):
    assert main(["--ref", "HEAD..HEAD", "--view", "net", "--color", "always"]) == 0
    output = capsysbinary.readouterr().out
    assert output == "\x1b[1m━━ NET DIFF HEAD..HEAD ━━\x1b[0m\nNo changes.\n".encode()


def test_whole_function_context_for_staged_and_range_paths(history, capsysbinary):
    filler = "".join(f"    value += {n}\n" for n in range(12))
    before = f"def review():\n{filler}    return value\n"
    after = before.replace("return value", "return value + 1")
    for path in ("one.py", "two.py"):
        with open(path, "w") as file:
            file.write(before)
    history("add", "one.py", "two.py")
    history("commit", "-qm", "add sample functions")
    for path in ("one.py", "two.py"):
        with open(path, "w") as file:
            file.write(after)
    history("add", "one.py", "two.py")

    assert main(["--staged", "one.py", "--color", "never"]) == 0
    assert b"\n def review():\n" not in capsysbinary.readouterr().out
    assert main(["-W", "--staged", "one.py", "--color", "never"]) == 0
    staged = capsysbinary.readouterr().out
    assert b"\n def review():\n" in staged and b"two.py" not in staged

    history("commit", "-qm", "change both functions")
    assert main(["--function-context", "--ref", "HEAD~1..HEAD", "one.py", "--color", "never"]) == 0
    output = capsysbinary.readouterr().out
    assert output.count(b"\n def review():\n") == 2
    assert b"two.py" not in output


def test_json_range_is_one_document_with_configured_algorithm(history, capsysbinary):
    import json

    history("config", "diff.algorithm", "patience")
    assert main(["--json", "--ref", "start..review"]) == 0
    result = json.loads(capsysbinary.readouterr().out)
    assert result["settings"]["algorithm"] == "patience"
    first, second, net = result["patches"]
    assert first["heading"].endswith(" intermediate")
    assert second["heading"].endswith(" final")
    assert net["heading"] == "Net diff start..review"
    assert "+result" in net["patch"] and "temporary" not in net["patch"]


def test_recent_count_selects_history_by_path_newest_first(history, capsysbinary):
    with open("other.txt", "w") as f:
        f.write("other\n")
    history("add", "other.txt")
    history("commit", "-qm", "unrelated")
    assert main(["-y", "-2", "sample.txt", "--color", "never"]) == 0
    out = capsysbinary.readouterr().out
    assert out.index(b" final ===") < out.index(b" intermediate ===")
    assert all(label not in out for label in (b"unrelated", b"initial", b"NET DIFF", b"No changes"))
    assert main(["-4", "sample.txt"]) == 0
    assert capsysbinary.readouterr().out.count(b"=== Commit ") == 3
    with pytest.raises(SystemExit):
        main(["-4", "--staged"])


def test_worktree_paths_are_filters_and_numeric_patch_name_is_escaped(history, capsysbinary):
    assert main(["--worktree", "sample.txt", "absent", "--color", "never"]) == 0
    assert b"-result\n+uncommitted" in capsysbinary.readouterr().out
    with open("-4", "w") as f:
        f.write("literal patch\n")
    assert main(["--", "-4"]) == 0
    assert b"literal patch" in capsysbinary.readouterr().out
