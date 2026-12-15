from copy import deepcopy

import pytest
from langchain_core.messages import AIMessage

from clanker_mode import clank, run_agent
from trace_test_helpers import message_bodies, read_records


class Reply:
    def __init__(self, content):
        self.content = content
        self.inputs = []

    def bind_tools(self, tools):
        self.tools = deepcopy(tools)
        return self

    def invoke(self, messages):
        self.inputs.append(deepcopy(messages))
        return AIMessage(
            content=self.content, response_metadata={"finish_reason": "stop"}
        )


def test_session_appends_and_replays_without_changing_earlier_bytes(shell, tmp_path):
    first = Reply("first answer")
    assert (
        run_agent("first question", shell, model=first, trace_dir=tmp_path)
        == "first answer"
    )
    (path,) = tmp_path.glob("*.jsonl")
    before = path.read_bytes()
    original = read_records(path)
    # A changing shell/backend must not rewrite the original system prompt.
    shell.history = None
    second = Reply("second answer")
    run_agent("follow-up", shell, model=second, trace_dir=tmp_path)
    assert path.read_bytes().startswith(before)
    assert path.read_bytes().endswith(b"\n")
    records = read_records(path)
    assert records[: len(original)] == original
    assert list(tmp_path.glob("*.jsonl")) == [path]
    assert [record["sequence"] for record in records] == list(range(len(records)))
    assert [m.type for m in second.inputs[0]] == ["system", "human", "ai", "human"]
    assert second.inputs[0][0].content == first.inputs[0][0].content
    assert [m.content for m in second.inputs[0][1:]] == [
        "first question",
        "first answer",
        "follow-up",
    ]
    assert len([r for r in records if r["type"] == "session"]) == 1
    tool_records = [r for r in records if r["type"] == "tools"]
    assert len(tool_records) == 1
    assert tool_records[0]["tools"] == first.tools == second.tools
    assert [r["status"] for r in records if r["type"] == "turn_end"] == [
        "success",
        "success",
    ]
    assert path.stat().st_mode & 0o777 == 0o600


def test_tool_definitions_changes_and_trace_rotation(tmp_path):
    from clanker_session import Session

    session = Session(tmp_path)
    tools = [{"type": "function", "function": {"name": "first"}}]
    session.record_tools(tools)
    session.record_tools(deepcopy(tools))
    tools[0]["function"]["name"] = "changed"
    session.record_tools(tools)
    records = [r for r in read_records(session.path) if r["type"] == "tools"]
    assert [r["tools"][0]["function"]["name"] for r in records] == ["first", "changed"]
    session.replace_trace()
    session.record_tools(tools)
    records = [r for r in read_records(session.path) if r["type"] == "tools"]
    assert len(records) == 1
    assert records[0]["tools"] == tools


def test_patch_instructions_reload_between_turns(shell, tmp_path, monkeypatch):
    import clanker_mode

    instructions = tmp_path / "apply_patch.md"
    instructions.write_text("First patch instructions.")
    monkeypatch.setattr(clanker_mode, "APPLY_PATCH_INSTRUCTIONS", instructions)
    first = Reply("done")
    run_agent("first", shell, model=first, trace_dir=tmp_path)
    instructions.write_text("Revised patch instructions.")
    second = Reply("done")
    run_agent("second", shell, model=second, trace_dir=tmp_path)
    for model, expected in ((first, "First patch instructions."), (second, "Revised patch instructions.")):
        patch = next(t for t in model.tools if t["function"]["name"] == "apply_patch")
        assert patch["function"]["description"] == expected
        assert "patch" in patch["function"]["parameters"]["properties"]
    (path,) = tmp_path.glob("*.jsonl")
    assert len([r for r in read_records(path) if r["type"] == "tools"]) == 2


def test_metadata_and_old_reasoning_stay_local_and_original_records_stay_intact(
    shell, tmp_path
):
    class Model(Reply):
        def invoke(self, messages):
            return AIMessage(
                content="answer",
                additional_kwargs={"reasoning_content": "saved reasoning"},
                response_metadata={"finish_reason": "stop", "custom": 123},
                usage_metadata={
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "total_tokens": 15,
                },
            )

    run_agent("question", shell, model=Model(""), trace_dir=tmp_path)
    (path,) = tmp_path.glob("*.jsonl")
    before = path.read_bytes()
    second = Reply("next answer")
    run_agent("next", shell, model=second, trace_dir=tmp_path)
    assert path.read_bytes().startswith(before)
    sent = second.inputs[0][-2]
    assert "reasoning_content" not in sent.additional_kwargs
    assert sent.response_metadata == {}
    assert sent.usage_metadata is None
    assistant = next(
        r
        for r in read_records(path)
        if r["type"] == "message" and r["message"]["role"] == "assistant"
    )
    assert assistant["message"]["reasoning_content"] == "saved reasoning"
    assert assistant["metadata"]["response"]["custom"] == 123
    assert assistant["metadata"]["response"]["langchain_usage"]["total_tokens"] == 15
    assert "usage" not in assistant["metadata"]
    assert "response" not in assistant["message"]


def test_extract_usage_prefers_normalized_then_provider_counts():
    from langchain_core.messages import AIMessage

    from clanker_session import extract_usage

    assert extract_usage(
        AIMessage(content="", usage_metadata={
            "input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
        })
    ) == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    assert extract_usage(AIMessage(content="")) is None

    provider = AIMessage(
        content="",
        response_metadata={"usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}},
    )
    assert extract_usage(provider) == {
        "prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4,
    }


def test_session_accumulates_turn_usage_and_formats_status_line(tmp_path):
    from langchain_core.messages import AIMessage

    from clanker_session import Session

    session = Session(tmp_path)
    assert session.usage_line() is None
    session.record_usage(AIMessage(content="", usage_metadata={
        "input_tokens": 10, "output_tokens": 5, "total_tokens": 15,
    }))
    assert session.usage_line() == "15 tokens"
    session.record_usage(AIMessage(content="", usage_metadata={
        "input_tokens": 2, "output_tokens": 3, "total_tokens": 5,
    }))
    assert session.usage_line() == "20 tokens"


def test_run_agent_accumulates_usage_across_turns(shell, tmp_path):
    from langchain_core.messages import AIMessage

    from clanker_mode import run_agent

    class Model(Reply):
        def invoke(self, messages):
            return AIMessage(
                content="answer",
                response_metadata={"finish_reason": "stop"},
                usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
            )

    run_agent("first", shell, model=Model(""), trace_dir=tmp_path)
    run_agent("second", shell, model=Model(""), trace_dir=tmp_path)

    from xonsh.built_ins import XSH

    from clanker_session import get_session

    session = get_session(XSH, tmp_path)
    assert session.usage_line() == "30 tokens"


def test_clear_preserves_file_and_starts_a_fresh_context(shell, tmp_path, capsys):
    run_agent(
        "secret earlier question",
        shell,
        model=Reply("earlier answer"),
        trace_dir=tmp_path,
    )
    (path,) = tmp_path.glob("*.jsonl")
    before = path.read_bytes()
    assert clank(["--clear"]) == 0
    assert "trace retained" in capsys.readouterr().out
    assert path.read_bytes().startswith(before)
    second = Reply("fresh")
    run_agent("new question", shell, model=second, trace_dir=tmp_path)
    assert [m.type for m in second.inputs[0]] == ["system", "human"]
    assert second.inputs[0][-1].content == "new question"
    records = read_records(path)
    assert any(r["type"] == "context_reset" for r in records)
    assert any(
        m["content"] == "secret earlier question" for m in message_bodies(records)
    )
    assert len(list(tmp_path.glob("*.jsonl"))) == 1


def test_manual_rollback_removes_one_turn_from_context_but_retains_trace(
    shell, tmp_path, capsys
):
    run_agent("first question", shell, model=Reply("first answer"), trace_dir=tmp_path)
    run_agent("second question", shell, model=Reply("second answer"), trace_dir=tmp_path)
    (path,) = tmp_path.glob("*.jsonl")
    before = path.read_bytes()

    assert clank(["--rollback"]) == 0
    assert "external side effects retained" in capsys.readouterr().out
    assert path.read_bytes().startswith(before)

    next_model = Reply("third answer")
    run_agent("third question", shell, model=next_model, trace_dir=tmp_path)
    assert [message.content for message in next_model.inputs[0][1:]] == [
        "first question",
        "first answer",
        "third question",
    ]
    records = read_records(path)
    rollback = next(r for r in records if r["type"] == "context_rollback")
    assert rollback["rolled_back_turn_id"] == 2
    assert rollback["during_turn_id"] is None
    assert any(
        body["content"] == "second question" for body in message_bodies(records)
    )


def test_model_can_rollback_prior_turn_without_removing_current_turn(shell, tmp_path):
    run_agent("bad exploration", shell, model=Reply("too much output"), trace_dir=tmp_path)

    class Model(Reply):
        calls = 0

        def bind_tools(self, tools):
            assert "rollback_turn" in {tool["function"]["name"] for tool in tools}
            return self

        def invoke(self, messages):
            self.inputs.append(deepcopy(messages))
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "rollback",
                            "name": "rollback_turn",
                            "args": {},
                            "type": "tool_call",
                        }
                    ],
                )
            return AIMessage(content="rolled back")

    model = Model("")
    assert (
        run_agent("forget that exploration", shell, model=model, trace_dir=tmp_path)
        == "rolled back"
    )
    assert [message.type for message in model.inputs[1]] == [
        "system",
        "human",
        "ai",
        "tool",
    ]
    assert model.inputs[1][1].content == "forget that exploration"
    assert "bad exploration" not in [message.content for message in model.inputs[1]]
    assert "external side effects remain unchanged" in model.inputs[1][-1].content
    (path,) = tmp_path.glob("*.jsonl")
    rollback = next(
        record for record in read_records(path) if record["type"] == "context_rollback"
    )
    assert rollback["rolled_back_turn_id"] == 1
    assert rollback["during_turn_id"] == 2


def test_repeated_steering_is_queued_as_one_ordered_message_at_response_boundary(
    shell, tmp_path
):
    class Model(Reply):
        calls = 0

        def invoke(self, messages):
            self.inputs.append(deepcopy(messages))
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="checking",
                    tool_calls=[
                        {
                            "id": "inspect",
                            "name": "execute_in_current_xonsh",
                            "args": {"code": 'print("small result")'},
                            "type": "tool_call",
                        }
                    ],
                )
            return AIMessage(content="adjusted")

    class Steering:
        calls = 0

        def invoke(self, model, messages):
            self.calls += 1
            answer = model.invoke(messages)
            if self.calls == 1:
                return answer, ["skip hidden directories", "keep the output short"]
            return answer, []

    model = Model("")
    events = []
    assert (
        run_agent(
            "inspect this",
            shell,
            model=model,
            trace_dir=tmp_path,
            steering=Steering(),
            on_event=lambda event, payload: events.append((event, payload)),
        )
        == "adjusted"
    )
    assert [
        (event, payload.content) for event, payload in events
        if event in {"user_message", "tool_result"}
    ] == [
        ("user_message", "inspect this"),
        ("tool_result", "small result\n"),
        ("user_message", model.inputs[1][-1].content),
    ]
    assert [message.type for message in model.inputs[1][-3:]] == [
        "ai",
        "tool",
        "human",
    ]
    assert model.inputs[1][-1].content.endswith(
        "1. skip hidden directories\n2. keep the output short"
    )
    (path,) = tmp_path.glob("*.jsonl")
    steering_record = next(
        record
        for record in read_records(path)
        if record.get("metadata", {}).get("steering")
    )
    assert steering_record["metadata"]["steering_messages"] == [
        "skip hidden directories",
        "keep the output short",
    ]


def test_interrupted_tool_calls_are_closed_without_retry_before_followup(
    shell, tmp_path
):
    class Model(Reply):
        def invoke(self, messages):
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "interrupted",
                        "name": "execute_in_current_xonsh",
                        "args": {"code": "raise KeyboardInterrupt()"},
                        "type": "tool_call",
                    },
                    {
                        "id": "unstarted",
                        "name": "execute_in_current_xonsh",
                        "args": {"code": "must_not_run = True"},
                        "type": "tool_call",
                    },
                ],
            )

    with pytest.raises(KeyboardInterrupt):
        run_agent("interrupt", shell, model=Model(""), trace_dir=tmp_path)
    assert "must_not_run" not in shell.ctx
    (path,) = tmp_path.glob("*.jsonl")
    before = path.read_bytes()
    next_model = Reply("recovered")
    assert (
        run_agent("continue", shell, model=next_model, trace_dir=tmp_path)
        == "recovered"
    )
    assert path.read_bytes().startswith(before)
    sent = next_model.inputs[0]
    assert [m.type for m in sent] == ["system", "human", "ai", "tool", "tool", "human"]
    assert sent[3].tool_call_id == "interrupted"
    assert "side effects may have occurred" in sent[3].content
    assert sent[4].tool_call_id == "unstarted"
    assert "not executed" in sent[4].content
    assert "must_not_run" not in shell.ctx
    records = read_records(path)
    assert any(
        r["type"] == "error" and r["error"]["class"] == "KeyboardInterrupt"
        for r in records
    )
    assert [r["status"] for r in records if r["type"] == "turn_end"] == [
        "interrupted",
        "success",
    ]


def test_api_error_is_retained_and_followup_has_prior_user_message(shell, tmp_path):
    class Model(Reply):
        def invoke(self, messages):
            raise RuntimeError("endpoint unavailable")

    with pytest.raises(RuntimeError, match="endpoint unavailable"):
        run_agent("question", shell, model=Model(""), trace_dir=tmp_path)
    next_model = Reply("back online")
    run_agent("retry", shell, model=next_model, trace_dir=tmp_path)
    assert [m.type for m in next_model.inputs[0]] == ["system", "human", "human"]
    (path,) = tmp_path.glob("*.jsonl")
    assert any(
        r["type"] == "error" and r["error"]["message"] == "endpoint unavailable"
        for r in read_records(path)
    )


def test_tail_reader_sees_complete_records_before_model_returns(shell, tmp_path):
    class Model(Reply):
        def invoke(self, messages):
            (path,) = tmp_path.glob("*.jsonl")
            assert path.read_bytes().endswith(b"\n")
            records = read_records(path)
            message = next(r for r in reversed(records) if r["type"] == "message")
            assert message["message"] == {
                "role": "user",
                "content": "live question",
            }
            assert not any(r["type"] == "turn_end" for r in records)
            return AIMessage(content="done")

    run_agent("live question", shell, model=Model(""), trace_dir=tmp_path)
    (path,) = tmp_path.glob("*.jsonl")
    assert read_records(path)[-1]["type"] == "turn_end"
    assert clank(["--trace"]) == 0


def test_current_turn_reasoning_is_retained_in_the_input_view(shell, tmp_path):
    class Model(Reply):
        calls = 0

        def invoke(self, messages):
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    additional_kwargs={"reasoning_content": "current reasoning"},
                    tool_calls=[
                        {
                            "id": "reasoning-call",
                            "name": "execute_in_current_xonsh",
                            "args": {"code": 'print("observed")'},
                            "type": "tool_call",
                        }
                    ],
                )
            assert (
                messages[-2].additional_kwargs["reasoning_content"]
                == "current reasoning"
            )
            return AIMessage(content="done")

    run_agent("question", shell, model=Model(""), trace_dir=tmp_path)


def test_malformed_tool_call_is_logged_but_not_replayed_as_a_pending_call(
    shell, tmp_path
):
    raw_call = {
        "id": "malformed",
        "type": "function",
        "function": {"name": "execute_in_current_xonsh", "arguments": "{bad json"},
    }

    class Model(Reply):
        def invoke(self, messages):
            return AIMessage(
                content="Invalid call", additional_kwargs={"tool_calls": [raw_call]}
            )

    with pytest.raises(RuntimeError, match="Invalid tool calls"):
        run_agent("question", shell, model=Model(""), trace_dir=tmp_path)
    next_model = Reply("recovered")
    run_agent("follow-up", shell, model=next_model, trace_dir=tmp_path)
    assert next_model.inputs[0][-2].tool_calls == []
    (path,) = tmp_path.glob("*.jsonl")
    records = read_records(path)
    assistant = next(
        r
        for r in records
        if r["type"] == "message" and r["message"]["role"] == "assistant"
    )
    assert assistant["metadata"]["invalid_tool_calls"]
    assert assistant["metadata"]["raw_tool_calls"] == [raw_call]
    assert "tool_calls" not in assistant["message"]


def test_trace_filenames_expand_only_when_needed_and_sort_by_time(tmp_path):
    from datetime import datetime

    from clanker_session import _create_trace_file

    # Hex microsecond offsets: 0000000, 1000000, 1000001, 1000002, 2000000.
    moments = [
        datetime(2026, 11, 12, 15, 30, 0, 0),
        datetime(2026, 11, 12, 15, 30, 16, 777216),
        datetime(2026, 11, 12, 15, 30, 16, 777217),
        datetime(2026, 11, 12, 15, 30, 16, 777218),
        datetime(2026, 11, 12, 15, 30, 33, 554432),
        datetime(2026, 11, 12, 15, 31, 0, 0),
    ]
    names = [_create_trace_file(tmp_path, moment).name for moment in moments]
    assert names == [
        "2026-11-12_1530.jsonl",
        "2026-11-12_1530_1.jsonl",
        "2026-11-12_1530_10.jsonl",
        "2026-11-12_1530_100.jsonl",
        "2026-11-12_1530_2.jsonl",
        "2026-11-12_1531.jsonl",
    ]
    assert sorted(names) == names


def test_trace_filename_collisions_preserve_existing_files(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime

    from clanker_session import _create_trace_file

    moment = datetime(2026, 11, 12, 15, 30, 12, 345678)
    original = _create_trace_file(tmp_path, moment)
    original.write_text("existing trace\n")
    with ThreadPoolExecutor(max_workers=4) as workers:
        paths = list(
            workers.map(lambda _: _create_trace_file(tmp_path, moment), range(12))
        )
    assert len(set(paths)) == 12
    assert any(len(path.stem.rsplit("_", 1)[-1]) == 8 for path in paths)
    assert original not in paths
    assert original.read_text() == "existing trace\n"
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in paths)


@pytest.mark.parametrize("ids", [[None], ["repeat", "repeat"]])
def test_unusable_call_ids_leave_followup_valid(shell, tmp_path, ids):
    class Invalid(Reply):
        def invoke(self, messages):
            return AIMessage(content="", tool_calls=[
                {"id": identifier, "name": "execute_in_current_xonsh", "args": {"code": "ran = True"}}
                for identifier in ids
            ])

    with pytest.raises(RuntimeError, match="tool call IDs"):
        run_agent("hello", shell, trace_dir=tmp_path, model=Invalid(""))
    recovery = Reply("ok")
    run_agent("try again", shell, trace_dir=tmp_path, model=recovery)
    assert "ran" not in shell.ctx
    assert all(not getattr(message, "tool_calls", []) for message in recovery.inputs[0])


def test_queued_steering_survives_interrupted_tool_batch(shell, tmp_path):
    class Steering:
        def invoke(self, model, messages):
            return (
                AIMessage(content="", tool_calls=[{
                    "id": "one", "name": "execute_in_current_xonsh",
                    "args": {"code": "raise KeyboardInterrupt()"},
                }]),
                ["take another look"],
            )

    with pytest.raises(KeyboardInterrupt):
        run_agent("go", shell, model=Reply(""), trace_dir=tmp_path, steering=Steering())
    followup = Reply("ok")
    run_agent("continue", shell, model=followup, trace_dir=tmp_path)
    tail = followup.inputs[0][-3:]
    assert [msg.type for msg in tail] == ["tool", "human", "human"]
    assert "take another look" in tail[1].content


def test_partial_usage_does_not_abort_answers_or_compaction(shell, tmp_path):
    from clanker_mode import compact_session
    from clanker_session import get_session

    class Model(Reply):
        def invoke(self, messages):
            return AIMessage(content=self.content, response_metadata={"usage": self.usage})

    model = Model("answer")
    model.usage = {"total_tokens": 25}
    assert run_agent("question", shell, model=model, trace_dir=tmp_path) == "answer"
    session = get_session(shell, tmp_path)
    assert session.usage_line() == "25 tokens"
    model.usage = {"total_tokens": "unknown", "prompt_tokens": None}
    assert run_agent("next", shell, model=model, trace_dir=tmp_path) == "answer"
    assert session.usage_line() == "25 tokens"
    model.usage = {"prompt_tokens": 10, "completion_tokens": 2}
    compact_session(session, shell, model=model)
    assert session.usage_line() == "37 tokens"
