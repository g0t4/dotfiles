from pathlib import Path

import pytest

from prompt_toolkit.document import Document

from clanker_attachments import discover_attachments, expand_attachments
from clanker_completion import ClankerReplCompleter


@pytest.mark.parametrize("location", [".agents/skills", "knowledge/skills"])
def test_attachment_discovery_and_repl_completion(tmp_path, monkeypatch, location):
    home = tmp_path / "home"
    global_skills = home / location
    global_skills.mkdir(parents=True)
    (global_skills / "README.md").write_text("Index")
    (global_skills / "check.md").write_text("Global instructions")
    (global_skills / "review.md").write_text("Review instructions")
    repo = tmp_path / "worktree"
    skills = repo / ".agents/local/skills"
    (skills / "check").mkdir(parents=True)
    local = skills / "check/SKILL.md"
    local.write_text("Local instructions")
    (repo / ".git").touch()
    subdir = repo / "subdir"
    subdir.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.chdir(subdir)

    assert discover_attachments() == {"check": local, "review": global_skills / "review.md"}
    complete = ClankerReplCompleter(tmp_path).get_completions
    [candidate] = complete(Document("Please /rev"), None)
    assert candidate.text == "/review"
    assert candidate.start_position == -4
    expanded = expand_attachments("Please inspect /tmp/data /review /check /check")
    assert expanded.startswith("Please inspect /tmp/data\n")
    assert "Global instructions" not in expanded
    assert expanded.count("Local instructions") == 1
    assert expanded.index("Review instructions") < expanded.index("Local instructions")
