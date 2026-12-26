import io

from prompt_toolkit.document import Document

from clanker_companion import Companion, excerpt
from clanker_completion import ClankerReplCompleter
from clanker_mode import clank


def test_only_fixed_events_until_answers_enabled(tmp_path, monkeypatch):
    import clanker_companion

    output = tmp_path / "cues"
    stage = tmp_path / "stage"
    stage.write_text(f'#!/bin/sh\ntest "$1" = companion || exit 2\ncat > "{output}"\n')
    stage.chmod(0o700)
    monkeypatch.setattr(clanker_companion, "STAGE", stage)
    reports = []
    companion = Companion(reports.append)
    companion.control("on")
    events = []
    notify = companion.observe(lambda *args: events.append(args))
    notify("thinking", None)
    notify("assistant_partial", "secret")
    notify("tool_start", {"private": True})
    companion.finish("private answer")
    companion.control("answers")
    companion.finish("answer\nquit\nflip")
    companion.stop()
    assert events[1] == ("assistant_partial", "secret")
    assert output.read_text().splitlines() == ["thinking", "tool", "done", "answer answer quit flip"]
    assert not companion.answers
    assert excerpt("x" * 100) == "x" * 95 + "…"


def test_stage_controls(tmp_path, shell):
    completions = ClankerReplCompleter(tmp_path).get_completions
    assert [c.text for c in completions(Document("/stage a"), None)] == ["answers"]
    assert clank(["--stage"], stdin=io.StringIO(), stderr=io.StringIO()) == 1
