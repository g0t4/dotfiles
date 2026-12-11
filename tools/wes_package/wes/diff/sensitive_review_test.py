import json
import random
import shutil
import string
import subprocess

import pytest

from wes.diff import sensitive_review
from wes.diff.side_by_side import added_lines, render_side_by_side


def test_allowlist_and_anchors(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    ignore_file = tmp_path / "git-tail" / "sensitive-ignore.txt"
    ignore_file.parent.mkdir()
    ignore_file.write_text("allowed-extra.lan\n")
    names = [
        "build21.lan", "192.168.1.26", "192.168.1.109", "surprise.lan",
        "wes.mcclure+qwen@gmail.com", "/Users/wesdemos", "g0t4/dotfiles/path",
        "~/repos/github/g0t4/private-demo", "allowed-extra.lan", "ask.lan",
    ]
    kinds = ["host", "ip", "ip", "host", "email", "local_path", "local_path", "private_repo", "host", "host"]
    model_output = {"findings": [
        {"id": i, "kind": kind, "subject": name}
        for i, (name, kind) in enumerate(zip(names, kinds), 1)
    ] + [{"id": 1, "kind": "host", "subject": "model-invented.lan"},
         {"id": 99, "kind": "host", "subject": "surprise.lan"}]}
    indexed = {i: ("settings.py", i, f'value = "{name}"') for i, name in enumerate(names, 1)}
    findings = sensitive_review._parse_findings(
        json.dumps(model_output), indexed, sensitive_review._allowlist(), "test-model",
    )
    assert [(item.line, item.source) for item in findings] == [(3, "test-model"), (4, "test-model"), (8, "test-model")]
    assert all(item.column == 10 for item in findings)


@pytest.mark.skipif(not shutil.which("gitleaks"), reason="requires Gitleaks")
def test_real_gitleaks_scans_one_commit_and_cache_hides_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("GIT_TAIL_REVIEW_PROFILE", "inkling-2-mini")
    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null",
           "-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]

    def run(*args):
        return subprocess.check_output([*git, *args], text=True).strip()

    run("init", "-q")
    generator = random.Random(42)
    token = "ghp_" + "".join(generator.choices(string.ascii_letters + string.digits, k=36))
    previous = "ghp_" + "".join(generator.choices(string.ascii_letters + string.digits, k=36))
    path = repo / "with spaces.py"
    path.write_text(f'old_token = "{previous}"\n')
    run("add", ".")
    run("commit", "-qm", "previous commit")
    path.write_text(f'old_token = "{previous}"\nnew_token = "{token}"\nserver = "test-internal.lan"\n')
    run("add", ".")
    run("commit", "-qm", "new commit")
    commit = run("rev-parse", "HEAD")
    model_calls = []

    def model(profile, additions, redacted, extras):
        model_calls.append(profile.model)
        assert set(additions) == {("with spaces.py", 2), ("with spaces.py", 3)}
        assert redacted == {("with spaces.py", 2)}
        yield sensitive_review.Finding("with spaces.py", 3, profile.model, "Unrecognized internal host")

    monkeypatch.setattr(sensitive_review, "_model_findings", model)
    result = sensitive_review.review_commit(git, repo, commit)
    assert not result.warnings
    assert [(finding.line, finding.source) for finding in result.findings] == [
        (2, "Gitleaks"), (3, "inkling-2-mini"),
    ]
    assert sensitive_review.review_commit(git, repo, commit) == result
    cache = next((tmp_path / "cache").rglob(f"{commit}.json"))
    assert all(value not in cache.read_text() for value in (token, previous, "test-internal.lan"))
    assert sensitive_review.review_commit(git, repo, commit, refresh=True) == result
    assert model_calls == ["inkling-2-mini", "inkling-2-mini"]


def test_annotation_stays_on_the_added_line_after_context_expands():
    patch = (
        b'diff --git "a/a\\tb" "b/a\\tb"\n--- "a/a\\tb"\n+++ "b/a\\tb"\n'
        b'@@ -7,2 +7,3 @@\n context\n+new line\n following\n'
        b'diff --git a/other b/other\n--- a/other\n+++ b/other\n'
        b'@@ -8 +8,2 @@\n+different file\n unchanged\n'
    )
    assert [(path, line.number) for path, line in added_lines(patch)] == [("a\tb", 8), ("other", 8)]
    notes = {("a\tb", 8): ["test-model · First issue", "Gitleaks · Second issue"]}
    for width in (63, 116):
        lines = render_side_by_side(patch, width=width, colored=False, annotations=notes).decode().splitlines()
        assert all(len(line) <= width for line in lines)
        added = next(i for i, line in enumerate(lines) if "new line" in line)
        model = next(i for i, line in enumerate(lines) if "test-model" in line)
        second = next(i for i, line in enumerate(lines) if "Gitleaks" in line)
        assert model == added + (width < 72)
        assert second == model + 1
        assert next(i for i, line in enumerate(lines) if "different file" in line) > second


def test_model_batches_exclude_detected_lines_and_cache_no_subjects():
    from types import SimpleNamespace

    class Client:
        def invoke(self, messages):
            added = json.loads(messages[1][1])
            assert [entry["added"] for entry in added] == ['host = "unknown-test.lan"']
            return SimpleNamespace(content=json.dumps({"findings": [
                {"id": added[0]["id"], "kind": "host", "subject": "unknown-test.lan"},
            ]}))

    additions = {
        ("settings.py", 1): 'token = "synthetic-secret-to-omit"',
        ("settings.py", 2): 'host = "unknown-test.lan"',
    }
    findings = list(sensitive_review._review_batches(Client(), "local-model", additions, {("settings.py", 1)}, set()))
    assert len(findings) == 1
    assert (findings[0].line, findings[0].note) == (2, "Unrecognized internal host")
    assert "unknown-test.lan" not in repr(findings)
