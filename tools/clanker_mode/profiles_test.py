from dataclasses import replace

import pytest
from langchain_core.messages import AIMessage

import clanker_mode
from clanker_mode import clank, get_session, retry_agent, run_agent
from clanker_profiles import (
    DEEPSEEK,
    INKLING,
    PROFILES,
    QWEN4,
    QWEN4_OFF,
    QWEN4_HIGH,
    get_model,
    resolve_profile,
)
from trace_test_helpers import read_records


class RecordingModel:
    def __init__(self):
        self.inputs = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.inputs.append(messages)
        return AIMessage(content="answer")


def test_retry_reuses_original_input_and_preserves_main_conversation(
    shell, monkeypatch
):
    model = RecordingModel()
    names = []

    def connect(xsh, name):
        names.append(name.name)
        return model

    monkeypatch.setattr(clanker_mode, "get_model", connect)
    assert clank(["--profile", "deepseek"]) == 0
    assert clank(["first"]) == 0
    assert clank(["second"]) == 0
    session = get_session(shell, clanker_mode.TRACE_DIR)
    original = session.outbound_bodies()
    assert clank(["--retry", "inkling-2-mini"]) == 0
    assert model.inputs[1] == model.inputs[2]
    assert session.outbound_bodies() == original
    assert names == ["deepseek", "deepseek", "inkling-2-mini"]
    assert shell.env["CLANKER_PROFILE"] == "deepseek"
    (branch,) = set(session.path.parent.glob("*.jsonl")) - {session.path}
    fork = next(r for r in read_records(branch) if r["type"] == "context_fork")
    copied = [r for r in read_records(branch) if r.get("metadata", {}).get("restored")]
    assert fork["message_count"] == len(copied) == 3
    assert [r["message"] for r in copied] == original[:3]
    assert (fork["source_session"], fork["source_turn"]) == (session.id, 2)
    session.clear()
    with pytest.raises(ValueError, match="No recent turn"):
        retry_agent(shell, session, "deepseek")


def test_profile_switch_retains_history_and_rejects_unknown(shell, monkeypatch):
    model = RecordingModel()
    monkeypatch.setattr(clanker_mode, "get_model", lambda xsh, name: model)
    run_agent("remember this", shell)
    assert clank(["--profile", "inkling-2-mini"]) == 0
    assert clank(["--profile", "unknown"]) == 1
    assert shell.env["CLANKER_PROFILE"] == "inkling-2-mini"
    run_agent("continue", shell)
    assert model.inputs[0] == model.inputs[1][:-2]


def test_switch_persists_for_new_shells_only(shell, tmp_path):
    from types import SimpleNamespace

    from clanker_profiles import initialize_profile, preference_path, selected_profile

    def start_shell(**env):
        other = SimpleNamespace(env={**shell.env, **env})
        initialize_profile(other)
        return other

    shell.env["XDG_STATE_HOME"] = str(tmp_path)
    earlier = start_shell(CLANKER_PROFILE="deepseek")
    assert clank(["--profile", "inkling-2-mini"]) == 0
    assert selected_profile(shell) == "inkling-2-mini"
    assert selected_profile(earlier) == "deepseek"
    assert selected_profile(start_shell(**earlier.env)) == "inkling-2-mini"

    # A redirected status query in an older shell must leave the saved choice alone.
    shell.env["CLANKER_PROFILE"] = "deepseek"
    assert clank(["--profile"]) == 0
    assert preference_path(shell).read_text().strip() == "inkling-2-mini"


@pytest.mark.parametrize(
    ("base", "effort"),
    [(INKLING, 0.42), (INKLING, 0), (INKLING, "low"), (DEEPSEEK, "max")],
)
def test_runtime_profile_client(shell, base, effort):
    original = resolve_profile(shell)
    profile = replace(
        base,
        name="worker",
        model="test",
        reasoning_effort=effort,
        temperature=0,
        max_output_tokens=256,
        request_timeout=9,
    )
    model = get_model(shell, profile)
    assert model.model_name == "test"
    assert model.temperature == 0 and model.max_tokens == 256
    assert model.root_client.timeout == 9
    if isinstance(effort, str):
        assert model.reasoning_effort == effort
    else:
        assert model.reasoning_effort is None
        assert model.extra_body["chat_template_kwargs"] == {"reasoning_effort": effort}
    assert "worker" not in PROFILES
    assert resolve_profile(shell) == original


@pytest.mark.parametrize(
    ("name", "effort"),
    [("deepseek", None), ("deepseek-low", "low"), ("deepseek-none", "none")],
)
def test_deepseek_presets_use_same_connection(shell, name, effort):
    shell.env["CLANKER_BASE_URL"] = "http://localhost:12345/v1"
    shell.env["CLANKER_MODEL"] = "test"
    assert clank(["--profile", name]) == 0
    profile = resolve_profile(shell)
    assert profile.base_url == shell.env["CLANKER_BASE_URL"]
    assert profile.model == "test"
    assert profile.api_key_env == DEEPSEEK.api_key_env
    assert get_model(shell).reasoning_effort == effort


def test_qwen4_effort_goes_through_chat_template(shell):
    for preset in (QWEN4_OFF, QWEN4_HIGH):
        profile = replace(
            preset, name="worker", model="qwen4-35b-a3b", base_url="http://build21:8032/v1"
        )
        model = get_model(shell, profile)
        assert model.reasoning_effort is None
        assert model.extra_body["chat_template_kwargs"] == {
            "reasoning_effort": preset.reasoning_effort
        }
    for name, effort in (
        ("qwen4-off", "off"),
        ("qwen4-low", "low"),
        ("qwen4-high", "high"),
        ("qwen4-xhigh", "xhigh"),
    ):
        assert name in PROFILES
        assert PROFILES[name].effort_in_template is True
        assert PROFILES[name].effort_levels == ("off", "low", "high", "xhigh")
        assert PROFILES[name].reasoning_effort == effort


@pytest.mark.parametrize(
    ("base", "settings"),
    [
        (DEEPSEEK, {"reasoning_effort": 0.42}),
        (DEEPSEEK, {"reasoning_effort": "xhigh"}),
        (INKLING, {"reasoning_effort": 1.0}),
        (INKLING, {"reasoning_effort": True}),
        (INKLING, {"temperature": -1}),
        (INKLING, {"max_output_tokens": 0}),
        (INKLING, {"request_timeout": 0}),
        (INKLING, {"max_rounds": 0}),
    ],
)
def test_invalid_profile_rejected_before_launch(base, settings):
    with pytest.raises(ValueError):
        replace(base, **settings)


def test_worker_round_budget_and_fork_trace(shell):
    class ToolModel(RecordingModel):
        def invoke(self, messages):
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "read",
                        "name": "execute_in_current_xonsh",
                        "args": {"code": "print(1)"},
                    }
                ],
            )

    run_agent("initial prompt", shell, model=RecordingModel())
    session = get_session(shell, clanker_mode.TRACE_DIR)
    before = session.outbound_bodies()
    profile = replace(INKLING, name="worker", max_rounds=1, reasoning_effort=0.42)
    with pytest.raises(RuntimeError, match="limit of 1"):
        retry_agent(shell, session, profile, model=ToolModel())
    assert session.outbound_bodies() == before
    (branch,) = set(session.path.parent.glob("*.jsonl")) - {session.path}
    start = next(r for r in read_records(branch) if r["type"] == "turn_start")
    assert start["profile"] == "worker"
    assert start["profile_settings"]["reasoning_effort"] == 0.42
    assert start["profile_settings"]["max_rounds"] == 1


def test_openai_profile_is_explicit_and_uses_responses(shell, monkeypatch):
    from wes.ai.profiles import LOCAL_PROFILES
    from clanker_profiles import selected_profile

    shell.env.pop("OPENAI_API_KEY", None)
    shell.env["CLANKER_BASE_URL"] = "http://localhost:1234"
    monkeypatch.setattr("clanker_profiles._openai_keychain", lambda: "test-only")
    model = get_model(shell, "openai-mini")
    assert selected_profile(shell) != "openai-mini"
    assert "openai-mini" not in LOCAL_PROFILES
    assert model.openai_api_base == "https://api.openai.com/v1"
    assert model.openai_api_key.get_secret_value() == "test-only"
    assert model.use_responses_api and model.store is False
    assert model.reasoning_effort == "low"
    shell.env["OPENAI_API_KEY"] = "override"
    assert get_model(shell, "openai-mini").openai_api_key.get_secret_value() == "override"
    with pytest.raises(ValueError, match="endpoint"):
        get_model(shell, replace(PROFILES["openai-mini"], base_url="http://localhost"))
