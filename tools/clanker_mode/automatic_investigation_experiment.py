"""Live A/B with fixed read-only tool results. Run explicitly with pytest -s."""

import pytest
from langchain_core.tools import tool
import clanker_mode as cm
from trace_test_helpers import read_records


@tool
def lookup(key: str):
    """Fetch a project record by key."""
    value = {"alpha": "river-427", "beta": "sky-931"}[key]
    return ("archived row\n" * 600) + f"Current value: {value}"


@pytest.mark.parametrize("profile", ["qwen4-low", "inkling-low"])
@pytest.mark.parametrize("automatic", [False, True])
def test_live_context(shell, tmp_path, monkeypatch, automatic, profile):
    monkeypatch.setattr(cm, "make_shell_tool", lambda xsh: lookup)
    # slop_grep is registered unconditionally now; the Reader below filters it out.
    monkeypatch.setattr(cm, "apply_patch", lookup)
    from wes.ai import web

    monkeypatch.setattr(web, "preview", lambda *args, **kwargs: "unavailable")
    session = cm.get_session(shell, tmp_path)
    client = cm.get_model(shell, profile)

    class Reader:
        def bind_tools(self, definitions):
            return client.bind_tools(
                [
                    d
                    for d in definitions
                    if d["function"]["name"]
                    in {"lookup", "begin_investigation", "conclude_investigation"}
                ]
            )

    def run(prompt):
        return cm.run_agent(
            prompt,
            shell,
            model=Reader(),
            session=session,
            profile=profile,
            auto_investigate=automatic,
            max_rounds=8,
        )

    first = run("Use lookup for alpha and beta. Tell me both current values.")
    second = run(
        "Without tools, repeat beta's value from your last answer. Reply with the value alone."
    )
    records = read_records(session.path)
    follow = next(
        r for r in records if r["type"] == "model_round" and r["turn_id"] == 2
    )
    print(
        profile,
        automatic,
        follow["stats"]["input"]["tokens"],
        first[:160],
        second[:100],
    )
    assert "river-427" in first and "sky-931" in first
    assert second.strip(" .\n`*") == "sky-931"
