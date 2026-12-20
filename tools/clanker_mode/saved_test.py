import io

import pytest

import clanker_mode
from clanker_mode import compact_session, run_agent
from clanker_saved import SavedConversations
from clanker_session import get_session
from session_test import Reply
from trace_test_helpers import message_bodies, read_records


def test_manage_list_and_legacy_list_alias(shell, tmp_path, monkeypatch):
    monkeypatch.setattr(clanker_mode, "TRACE_DIR", tmp_path / "traces")
    monkeypatch.setattr(clanker_mode, "SAVED_DIR", tmp_path / "saved")

    managed = io.StringIO()
    legacy = io.StringIO()
    assert clanker_mode.clank(["manage", "list"], stdout=managed) == 0
    assert clanker_mode.clank(["--list"], stdout=legacy) == 0
    assert managed.getvalue() == legacy.getvalue() == "No saved Clanker conversations.\n"

    errors = io.StringIO()
    assert clanker_mode.clank(["manage", "unknown"], stderr=errors) == 2
    assert "unknown manage command" in errors.getvalue()


def test_save_restore_and_rename_preserve_active_context(shell, tmp_path):
    traces = tmp_path / "traces"
    saved = SavedConversations(tmp_path / "saved")
    run_agent("How do I print in Python?", shell, model=Reply("Use print"), trace_dir=traces)
    session = get_session(shell, traces)

    snapshot = saved.save(session)
    assert snapshot["title"] == "How do I print in Python?"
    path = tmp_path / "saved" / f"{snapshot['conversation_id']}.json"
    assert path.stat().st_mode & 0o777 == 0o600

    renamed = saved.rename(session, "how to print in python")
    assert renamed["conversation_id"] == snapshot["conversation_id"]
    session.clear()
    restored = saved.restore(session, "print in python")
    assert restored["title"] == "how to print in python"

    followup = Reply("continued")
    run_agent("show an example", shell, model=followup, trace_dir=traces)
    assert [message.content for message in followup.inputs[0][-3:]] == [
        "How do I print in Python?",
        "Use print",
        "show an example",
    ]
    assert [message.type for message in followup.inputs[0]] == [
        "system",
        "human",
        "ai",
        "human",
    ]
    records = read_records(session.path)
    assert any(record["type"] == "context_restore" for record in records)


def test_saved_conversations_sort_by_restore_usage(shell, tmp_path):
    traces = tmp_path / "traces"
    saved = SavedConversations(tmp_path / "saved")
    run_agent("rare", shell, model=Reply("one"), trace_dir=traces)
    session = get_session(shell, traces)
    rare = saved.save(session, "rare")
    session.clear()
    run_agent("favorite", shell, model=Reply("two"), trace_dir=traces)
    favorite = saved.save(session, "favorite")

    saved.restore(session, favorite["conversation_id"])
    saved.restore(session, favorite["conversation_id"])
    saved.restore(session, rare["conversation_id"])

    listed = saved.list()
    assert [item["title"] for item in listed] == ["favorite", "rare"]
    assert [item["restore_count"] for item in listed] == [2, 1]


def test_compaction_replaces_input_view_but_retains_original_trace(shell, tmp_path):
    run_agent("large question", shell, model=Reply("large answer"), trace_dir=tmp_path)
    session = get_session(shell, tmp_path)
    before = session.path.read_bytes()

    count, summary = compact_session(
        session, shell, model=Reply("User is investigating Python printing.")
    )

    assert count == 3
    assert summary == "User is investigating Python printing."
    assert session.path.read_bytes().startswith(before)
    assert [message.type for message in session.outbound()] == ["system", "system"]
    assert "Compacted prior conversation" in session.outbound()[-1].content
    records = read_records(session.path)
    assert any(record["type"] == "context_compaction" for record in records)
    assert any(
        body["content"] == "large question" for body in message_bodies(records)
    )


def test_legacy_restore_rollback_preserves_turns_and_attached_steering(shell, tmp_path):
    import json

    from langchain_core.messages import HumanMessage

    saved = SavedConversations(tmp_path / "saved")
    session = get_session(shell, tmp_path)
    for question in ["first", "second"]:
        run_agent(question, shell, model=Reply(question + " answer"), trace_dir=tmp_path)
        session.add_message(HumanMessage("extra"), steering=True)
    snapshot = saved.save(session)
    for record in snapshot["messages"]:
        record["turn_id"] = 0
    path = saved.directory / f"{snapshot['conversation_id']}.json"
    path.write_text(json.dumps(snapshot))
    session.clear()
    saved.restore(session)
    session.rollback_previous_turn()
    assert [m.content for m in session.outbound()[1:]] == ["first", "first answer", "extra"]
    session.rollback_previous_turn()
    assert len(session.outbound()) == 1


def test_compact_save_restore_without_an_intervening_turn(shell, tmp_path):
    saved = SavedConversations(tmp_path / "saved")
    session = get_session(shell, tmp_path)
    run_agent("question", shell, model=Reply("answer"), trace_dir=tmp_path)
    compact_session(session, shell, model=Reply("keep this"))
    assert saved.save(session)["title"] == "question"
    session.clear()
    saved.restore(session)
    assert session.outbound()[-1].content.endswith("keep this")


def test_invalid_snapshots_and_overlapping_restores(shell, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from clanker_session import Session

    saved = SavedConversations(tmp_path / "saved")
    session = get_session(shell, tmp_path)
    run_agent("hello", shell, model=Reply("world"), trace_dir=tmp_path)
    saved.save(session)
    for i, invalid in enumerate([b"[]", b"{}", b"\xff", b'{"title":42}']):
        (saved.directory / f"bad{i}.json").write_bytes(invalid)
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda _: saved.restore(Session(tmp_path)), range(8)))
    (snapshot,) = saved.list()
    assert snapshot["restore_count"] == 8


def test_manage_extra_argument_cannot_become_a_model_prompt(shell, tmp_path, monkeypatch):
    monkeypatch.setattr(clanker_mode, "TRACE_DIR", tmp_path)
    monkeypatch.setattr(clanker_mode, "run_agent", lambda *a, **kw: pytest.fail("ran model"))
    errors = io.StringIO()
    assert clanker_mode.clank(["manage", "clear", "extra"], stderr=errors) == 2
    assert "takes no arguments" in errors.getvalue()


@pytest.mark.parametrize("part", ["--saved", "--trace", "--both", None])
def test_manage_delete_uses_restore_query_and_preserves_live_context(shell, tmp_path, part):
    session = get_session(shell, tmp_path)
    run_agent("hello", shell, trace_dir=tmp_path, model=Reply("world"))
    saved = SavedConversations(clanker_mode.SAVED_DIR)
    snapshot = saved.save(session, "A named conversation")
    path = session.path
    before = session.outbound_bodies()
    selector = [part] if part else []
    query = snapshot["conversation_id"][:12] if part == "--trace" else "named conv"
    assert clanker_mode.clank(["manage", "delete", *selector, query]) == 0
    assert path.exists() == (part == "--saved")
    assert bool(saved.list()) == (part == "--trace")
    assert session.outbound_bodies() == before
    run_agent("continue", shell, trace_dir=tmp_path, model=Reply("ok"))
    assert read_records(session.path)[-1]["status"] == "success"
    if part == "--trace":
        assert clanker_mode.clank(["manage", "delete", query]) == 0
        assert saved.list() == []


def test_delete_legacy_shared_trace_and_ambiguous_queries(shell, tmp_path):
    import json

    session = get_session(shell, tmp_path)
    saved = SavedConversations(clanker_mode.SAVED_DIR)
    for title in ["project one", "project two"]:
        session.clear()
        run_agent(title, shell, trace_dir=tmp_path, model=Reply("ok"))
        snapshot = saved.save(session, title)
        del snapshot["trace_session_id"]
        (saved.directory / f"{snapshot['conversation_id']}.json").write_text(json.dumps(snapshot))
    original = session.path
    for query, error in [("", "Usage"), ("project", "ambiguous"), ("missing", "matches"), ("one", "shared")]:
        with pytest.raises(RuntimeError, match=error):
            saved.delete(session, query, "both")
        assert original.exists() and len(saved.list()) == 2
    saved.delete(session, "one", "saved")
    saved.delete(session, "two", "both")
    assert not original.exists() and saved.list() == []


def test_delete_restored_snapshot_targets_original_closed_shell(shell, tmp_path, monkeypatch):
    from clanker_session import Session

    source = get_session(shell, tmp_path)
    saved = SavedConversations(clanker_mode.SAVED_DIR)
    run_agent("source", shell, trace_dir=tmp_path, model=Reply("ok"))
    snapshot = saved.save(source)
    current = Session(tmp_path)
    saved.restore(current, snapshot["conversation_id"])
    saved.save(current, "new title")
    with pytest.raises(RuntimeError, match="running shell"):
        saved.delete(current, "new title", "both")
    def exited(pid, signal):
        assert pid == source.pid
        raise ProcessLookupError
    monkeypatch.setattr("clanker_saved.os.kill", exited)
    saved.delete(current, "new title", "both")
    assert current.path.exists() and not source.path.exists()


def test_restore_records_active_messages_before_any_followup(shell, tmp_path):
    from clanker_session import Session

    saved = SavedConversations(tmp_path / "saved")
    run_agent("original", shell, model=Reply("summary"), trace_dir=tmp_path)
    source = get_session(shell, tmp_path)
    source.messages[-1]["message"]["reasoning_content"] = "private scratch"
    snapshot = saved.save(source, "sample")
    target = Session(tmp_path)
    saved.restore(target, "sample")
    saved.delete(target, "sample", "saved")
    records = read_records(target.path)
    boundary, *copies = records[2:]
    assert boundary["type"] == "context_restore"
    assert boundary["message_count"] == len(copies) == 3
    assert copies == target.messages
    assert [r["message"] for r in copies] == source.outbound_bodies() == target.outbound_bodies()
    assert all(r["metadata"] == {"restored": True, "context_sequence": 2} for r in copies)
    assert [r["sequence"] for r in records] == list(range(len(records)))
    assert "reasoning_content" in snapshot["messages"][-1]["message"]
