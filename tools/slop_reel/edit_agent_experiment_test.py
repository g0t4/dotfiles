"""Exercise the ordinary edit guard against sustained audio and isolated peaks."""

import pytest

from edit_agent_experiment import require_quiet_cut_boundaries


def test_cut_inside_sustained_sound_is_rejected_with_alternatives():
    peaks = [0.0] * 500
    peaks[200:300] = [0.04] * 100
    with pytest.raises(ValueError, match="cross sustained waveform activity") as error:
        require_quiet_cut_boundaries(
            [{"source": "A", "in": 0.1, "out": 0.5}], {"A": peaks}
        )
    assert '"outward_quiet_marker": 0.65' in str(error.value)


def test_cut_at_onset_or_isolated_peak_is_allowed():
    peaks = [0.0] * 500
    peaks[100:200] = [0.04] * 100
    peaks[400] = 0.2
    require_quiet_cut_boundaries([{"source": "A", "in": 0.2, "out": 0.8}], {"A": peaks})


@pytest.mark.parametrize(
    ("model", "expected_role"),
    [("qwen4-35b-a3b", "tool"), ("deepseek-v4-flash-vision", "user")],
)
def test_agent_sends_and_traces_tool_images(
    monkeypatch, tmp_path, model, expected_role
):
    import json
    from pathlib import Path

    import edit_agent_experiment as experiment

    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    monkeypatch.setenv("SLOP_REEL_MODEL", model)
    monkeypatch.setattr(experiment, "duration", lambda path: 2.0)
    monkeypatch.setattr(experiment, "video_frames", lambda path: [image])
    replies = []

    def request(_url, endpoint, body):
        assert endpoint == "chat/completions"
        if len(body["messages"]) == 1:
            message = {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "call_frames",
                        "type": "function",
                        "function": {
                            "name": "get_video",
                            "arguments": '{"source":"A"}',
                        },
                    }
                ],
            }
        else:
            replies.extend(body["messages"][2:])
            message = {"role": "assistant", "content": "A from 0 to 1 seconds."}
        return {"choices": [{"message": message}]}

    monkeypatch.setattr(experiment, "request", request)
    result = experiment.run(
        {"A": tmp_path / "a.mp4"}, {}, tmp_path, None, False, None, list_only=True
    )
    assert len(replies) == 1
    reply = replies[0]
    assert reply["role"] == expected_role
    assert reply["content"][-1] == image
    text = reply["content"][0]["text"]
    records = [
        json.loads(line) for line in Path(result["trace"]).read_text().splitlines()
    ]
    record = [r for r in records if r["type"] == "message"][2]
    assert record["message"] == reply
    assert "elapsed_ms" in record["metadata"]["tool_timing"]
    if expected_role == "user":
        header, text = text.split("\n", 1)
        assert "call_frames" in header
        assert record["metadata"]["tool_call_id"] == "call_frames"
    else:
        assert reply["tool_call_id"] == "call_frames"
    assert json.loads(text)["file"] == "a.mp4"
