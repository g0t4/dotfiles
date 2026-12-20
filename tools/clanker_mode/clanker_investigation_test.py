import io

import pytest
from langchain_core.messages import AIMessage

import clanker_mode
from clanker_mode import clank, run_agent
from trace_test_helpers import read_records


class Script:
    def __init__(self, *rounds):
        self.inputs = []
        self.rounds = iter(rounds)

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.inputs.append(messages)
        calls = next(self.rounds, ())
        return AIMessage(content="" if calls else "done", tool_calls=list(calls))


begin = dict(
    name="begin_investigation", id="start", args={"purpose": "find the source"}
)
search = dict(
    name="execute_in_current_xonsh",
    id="search",
    args={"code": 'found = 42\nprint("noisy output")'},
)
end = dict(
    name="conclude_investigation", id="finish", args={"findings": "See source.py"}
)


def test_merge_keeps_both_original_pairs_and_trace_keeps_everything(shell, tmp_path):
    model = Script([begin], [search], [end])
    events = []
    run_agent(
        "help",
        shell,
        model=model,
        trace_dir=tmp_path,
        on_event=lambda name, payload: events.append((name, payload)),
    )
    assert [(name, value) for name, value in events if name.startswith("investigation")] == [
        ("investigation", "model"),
        ("investigation_end", True),
    ]
    initial, opened, explored, resumed = model.inputs
    assert initial[-1].type == "human"
    assert "open" in opened[-1].content
    assert explored[-1].content == "noisy output\n"
    assert shell.ctx["found"] == 42
    assert [m.type for m in resumed] == ["system", "human", "ai", "tool", "ai", "tool"]
    assert resumed[:4] == opened
    assert resumed[-2].tool_calls[0]["id"] == resumed[-1].tool_call_id == "finish"
    assert resumed[-1].name == "conclude_investigation"
    assert "Intermediate messages removed" in resumed[-1].content
    assert "See source.py" not in resumed[-1].content
    assert resumed[-2].tool_calls[0]["args"] == end["args"]
    (path,) = tmp_path.glob("*.jsonl")
    records = read_records(path)
    (merge,) = [r for r in records if r["type"] == "context_investigation"]
    assert merge["projection"] == "boundary_pairs"
    assert records[merge["begin_sequence"]]["message"]["tool_calls"][0]["id"] == "start"
    assert records[merge["result_sequence"]]["message"]["tool_call_id"] == "finish"
    assert str(path) in resumed[-1].content
    assert "noisy output" in path.read_text()
    follow = Script()
    run_agent("continue", shell, model=follow, trace_dir=tmp_path)
    assert follow.inputs[0][:6] == resumed
    assert "noisy output" not in str(follow.inputs)


@pytest.mark.parametrize("findings", [" ", "keep this"])
def test_user_start_keeps_mid_search_steering_local(shell, tmp_path, findings):
    class Steer:
        def invoke(self, model, messages):
            opening = not model_script.inputs
            return model.invoke(messages), ["check dotfiles too"] if opening else []

    events = []
    model_script = Script([search], [dict(end, args={"findings": findings})])
    run_agent(
        "help",
        shell,
        model=model_script,
        trace_dir=tmp_path,
        investigate=True,
        steering=Steer(),
        on_event=lambda name, payload: events.append((name, payload)),
    )
    first, exploring, resumed = model_script.inputs
    assert [(name, value) for name, value in events if name.startswith("investigation")] == [
        ("investigation", "user"),
        ("investigation_end", bool(findings.strip())),
    ]
    assert first[-1].name == "begin_investigation"
    assert "check dotfiles too" in exploring[-1].content
    assert "check dotfiles too" not in str(resumed)
    assert "check dotfiles too" in next(tmp_path.glob("*.jsonl")).read_text()
    assert [m.content for name, m in events if name == "user_message"] == [
        "help",
        exploring[-1].content,
    ]
    assert [m.type for m in resumed] == ["system", "human"] + (
        ["ai", "tool"] * 2 if findings.strip() else []
    )
    assert "noisy output" not in str(resumed)


def test_invalid_boundaries_do_not_hide_calls(shell, tmp_path):
    model = Script([end], [begin, search], [begin], [begin], [end, search], [end])
    run_agent("help", shell, model=model, trace_dir=tmp_path)
    assert "No open" in model.inputs[1][-1].content
    for index in (2, 5):
        assert "alone" in model.inputs[index][-2].content
        assert model.inputs[index][-1].content == "noisy output\n"
    assert "Already investigating" in model.inputs[4][-1].content
    assert model.inputs[-1][-2].tool_calls[0]["args"] == end["args"]


def test_unfinished_investigation_preserves_work_and_expires(shell, tmp_path):
    with pytest.raises(RuntimeError, match="limit"):
        run_agent(
            "help",
            shell,
            model=Script([begin], [search]),
            trace_dir=tmp_path,
            max_rounds=2,
        )
    follow = Script([end])
    run_agent("continue", shell, model=follow, trace_dir=tmp_path)
    assert follow.inputs[0][-2].content == "noisy output\n"
    assert "No open" in follow.inputs[1][-1].content


def test_slash_investigate_starts_before_first_inference(shell, monkeypatch):
    model = Script([end])
    monkeypatch.setattr(clanker_mode, "get_model", lambda *args: model)
    assert clank(["/investigate", "find it"], stdout=io.StringIO()) == 0
    first, resumed = model.inputs
    assert first[1].content == "find it"
    assert first[-1].name == "begin_investigation"
    assert resumed[-2].tool_calls[0]["args"] == end["args"]


@pytest.mark.parametrize("automatic", [False, True])
def test_stale_rollback_request_preserves_prior_turn(shell, tmp_path, automatic):
    session = clanker_mode.get_session(shell, tmp_path)
    run_agent("prior", shell, model=Script(), session=session)
    stale = dict(name="rollback_turn", id="undo", args={})
    model = Script([stale])
    run_agent("current", shell, model=model, session=session, auto_investigate=automatic)
    results = [m.content for m in model.inputs[-1] if m.type == "tool"]
    assert results == ["Unknown tool: rollback_turn"]
    assert session.outbound()[1].content == "prior"
    assert not any(r["type"] == "context_rollback" for r in read_records(session.path))
    assert clank(["manage", "rollback"], stdout=io.StringIO()) == 0
    assert [m.content for m in session.outbound()[1:]] == ["prior", "done"]


def test_new_steering_at_close_goes_to_parent(shell, tmp_path):
    class Steer:
        def invoke(self, model, messages):
            updates = (
                ["now check tests"]
                if messages[-1].name == "begin_investigation"
                else []
            )
            return model.invoke(messages), updates

    model_script = Script([end])
    run_agent(
        "help",
        shell,
        model=model_script,
        trace_dir=tmp_path,
        investigate=True,
        steering=Steer(),
    )
    resumed = model_script.inputs[-1]
    assert resumed[-3].tool_calls[0]["args"] == end["args"]
    assert "now check tests" in resumed[-1].content


def test_premature_answer_is_replaced_after_investigation_closes(shell, tmp_path):
    events = []
    model = Script([search], [], [dict(search, id="verify")], [end], [])
    run_agent("help", shell, model=model, trace_dir=tmp_path, investigate=True,
              on_event=lambda name, payload: events.append((name, payload)))
    _, _, retry, verified, resumed = model.inputs
    assert verified[-1].tool_call_id == "verify"
    assert retry[-2].content == "done"
    assert "conclude_investigation" in retry[-1].content
    assert resumed[-2].tool_calls[0]["args"] == end["args"]
    assert retry[-1] not in resumed and retry[-2] not in resumed
    assert [m.content for name, m in events if name == "user_message"] == ["help"]
    records = read_records(next(tmp_path.glob("*.jsonl")))
    reminders = [r for r in records if r.get("metadata", {}).get("investigation_reminder")]
    assert len(reminders) == 1 and reminders[0]["metadata"]["synthetic"]
    assert records[-1]["status"] == "success"


def test_repeated_premature_answer_fails_without_looping(shell, tmp_path):
    model = Script([begin], [], [])
    with pytest.raises(RuntimeError, match="conclude_investigation"):
        run_agent("help", shell, model=model, trace_dir=tmp_path, max_rounds=6)
    assert len(model.inputs) == 3
    records = read_records(next(tmp_path.glob("*.jsonl")))
    assert records[-1]["status"] == "error"
    assert not any(r["type"] == "context_investigation" for r in records)


def test_premature_answer_at_round_limit_does_not_leave_a_reminder(shell, tmp_path):
    model = Script([])
    with pytest.raises(RuntimeError, match="limit"):
        run_agent("help", shell, model=model, trace_dir=tmp_path, investigate=True, max_rounds=1)
    records = read_records(next(tmp_path.glob("*.jsonl")))
    assert records[-1]["status"] == "error"
    assert not any(r.get("metadata", {}).get("investigation_reminder") for r in records)


def test_auto_direct_and_batched_tool_followup(shell, tmp_path):
    assert clank(["--auto-investigate", "on"], stdout=io.StringIO()) == 0
    session = clanker_mode.get_session(shell, clanker_mode.TRACE_DIR)
    events = []
    def run(model):
        return run_agent("help", shell, model=model, session=session,
                         on_event=lambda event, _: events.append(event))
    run(Script())
    assert "investigation" not in events
    model = Script([search, dict(search, id="two")], [dict(search, id="three")])
    run(model)
    assert events.count("investigation") == events.count("investigation_end") == 1
    assert len(model.inputs) == 3
    assert len([m for m in model.inputs[-1] if m.type == "tool"]) == 3
    assert sum("Clanker context notice" in m.content for m in model.inputs[-1]) == 1
    assert [m.type for m in session.outbound()] == ["system","human","ai","human","ai"]
    assert "noisy output" in session.path.read_text()
    assert "noisy output" not in str(session.outbound())
    assert session.outbound()[2].content == "done"
    first = session.outbound()[-1].content
    assert first.startswith("[I made 3 tool calls across 3 model rounds.")
    assert "I summarized my work below at Clanker's request." in first
    assert "Clanker removed the intermediate steps from active context" in first
    run(Script([search]))
    second = session.outbound()[-1].content
    assert "1 tool call across 2 model rounds" in second
    assert session.outbound()[-3].content == first
    records = read_records(session.path)
    merges = [r for r in records if r["type"] == "context_investigation"]
    assert [r["summary_prefix"] + "done" for r in merges] == [first, second]
    for merge in merges:
        start, end = merge["begin_sequence"], merge["result_sequence"]
        assert f"{session.path} (JSONL sequences {start}-{end})" in merge["summary_prefix"]
        assert records[start]["metadata"]["investigating"]
        assert records[end]["message"]["content"] == "done"
    assert clank(["--auto-investigate", "off"], stdout=io.StringIO()) == 0
    run(Script([search]))
    assert "noisy output" in str(session.outbound())


def test_auto_failure_and_clean_retry(shell, tmp_path):
    session = clanker_mode.get_session(shell, tmp_path)
    with pytest.raises(RuntimeError, match="limit"):
        run_agent("check", shell, session=session, model=Script([search]),
                  auto_investigate=True, max_rounds=1)
    assert "noisy output" not in str(session.outbound())
    assert "side effects" in session.outbound()[-1].content
    assert shell.ctx["found"] == 42
    retry = Script()
    clanker_mode.retry_agent(shell, session, None, model=retry)
    assert [m.type for m in retry.inputs[0]] == ["system","human"]
    assert retry.inputs[0][-1].content == "check"


def test_tool_result_already_on_disk_before_next_inference(shell, tmp_path):
    class CheckDisk(Script):
        def invoke(self, messages):
            records = read_records(next(tmp_path.glob("*.jsonl")))
            bodies = [r["message"] for r in records if r["type"] == "message"]
            if not self.inputs:
                assert bodies[-1] == {"role": "user", "content": "help"}
                return super().invoke(messages)
            assert [b["role"] for b in bodies] == ["system", "user", "assistant", "tool"]
            assert bodies[-1]["content"] == "noisy output\n"
            assert bodies[-1]["tool_call_id"] == "search"
            raise RuntimeError("second inference rejected")

    with pytest.raises(RuntimeError, match="second inference rejected"):
        run_agent("help", shell, model=CheckDisk([search]), trace_dir=tmp_path)
