"""Agent capability validation against actual decoded source frames."""

import json
from threading import Event

import pytest
from langchain_core.messages import AIMessage

from chat import Chat
from commands import Commands
from fixtures import generate
from video_tools import VideoTools


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("agent-video")) / "one-black.mp4"


def test_tool_pagination_bounds_and_exact_frame_identity(video):
    access = VideoTools(video, Commands(), Event())
    access.position = 0.5
    info, _ = access.execute({"mode": "info"})
    assert json.loads(info)["playhead_frame"] == 15
    info, images = access.execute({"mode": "current"})
    assert json.loads(info)["returned_indices"] == [15]
    measurement = json.loads(info)["measured_frames"][0]
    assert measurement["mean_luma_0_255"] < 3
    assert measurement["near_black_fraction_luma_below_12"] > 0.99
    assert "Source frame 15" in images[0]["text"]
    info, _ = access.execute({"mode": "time", "start": 0.49, "end": 0.51})
    assert json.loads(info)["returned_indices"] == [15]
    seen, offset = [], 0
    while True:
        info, _ = access.execute({"mode": "changes", "offset": offset, "limit": 2})
        page = json.loads(info)
        seen.extend(page["returned_indices"])
        if page["next_offset"] is None:
            break
        offset = page["next_offset"]
    assert seen[0] == 0
    assert 15 in seen and 16 in seen
    assert seen == sorted(set(seen))
    assert len(seen) == page["total_candidates"]
    with pytest.raises(ValueError):
        access.execute({"mode": "frames", "start": 1.5, "end": 10})
    with pytest.raises(ValueError):
        access.execute({"mode": "time", "start": float("nan")})
    with pytest.raises(ValueError):
        access.execute({"limit": 500})
    access.cancelled.set()
    with pytest.raises(RuntimeError, match="cancelled"):
        access.execute({"mode": "current"})


@pytest.mark.parametrize("model_name", ["qwen4-35b-a3b", "deepseek-v4-flash-vision"])
def test_agent_gets_images_without_user_attachment_and_replays_tools(
    tmp_path, video, model_name
):
    class Agent:
        model = model_name

        def __init__(self):
            self.requests = []

        def bind_tools(self, tools):
            assert tools[0].name == "inspect_video"
            return self

        async def ainvoke(self, messages):
            self.requests.append(messages)
            if len(self.requests) == 1:
                return AIMessage(
                    "",
                    tool_calls=[
                        {
                            "id": "frames1",
                            "name": "inspect_video",
                            "args": {"mode": "frames", "start": 14, "end": 16},
                        }
                    ],
                )
            (result,) = [m for m in messages if isinstance(m.content, list)]
            assert result.type == "tool"
            assert result.tool_call_id == "frames1"
            assert result.content[0]["type"] == "text"
            assert any(block["type"] == "image_url" for block in result.content)
            if len(self.requests) == 2:
                assert messages[-1] == result
            return AIMessage("Black source frame 15 at 0.500000s.")

    agent = Agent()
    access = VideoTools(video, Commands(), Event())
    chat = Chat(tmp_path, agent, video=access)
    assert "frame 15" in chat.ask("Any black frames?", {"playhead_seconds": 0})
    assert agent.requests[0][-1].content == "Any black frames?"
    before = chat.session.path.read_bytes()
    chat.ask("Thanks")
    assert chat.session.path.read_bytes().startswith(before)
    records = [json.loads(line) for line in chat.session.path.read_text().splitlines()]
    (reply,) = [
        r for r in records if isinstance(r.get("message", {}).get("content"), list)
    ]
    assert reply["message"]["role"] == "tool"
    assert reply["message"]["tool_call_id"] == "frames1"
    chat.close()


def test_cancelled_tool_is_closed_and_next_turn_can_continue(tmp_path, video):
    import sys
    import threading

    started = Event()

    class Agent:
        def __init__(self):
            self.count = 0

        def bind_tools(self, tools):
            return self

        async def ainvoke(self, messages):
            self.count += 1
            if self.count == 1:
                return AIMessage(
                    "",
                    tool_calls=[{"id": "cancel1", "name": "inspect_video", "args": {}}],
                )
            assert any(
                m.type == "tool" and m.tool_call_id == "cancel1" for m in messages
            )
            return AIMessage("Ready for another request.")

    cancelled = Event()
    access = VideoTools(video, Commands(), cancelled)
    original = access.execute

    def slow(args):
        started.set()
        access.commands.output([sys.executable, "-c", "import time; time.sleep(20)"])
        return original(args)

    access.execute = slow
    chat = Chat(tmp_path, Agent(), video=access)
    chat.cancelled = cancelled
    result = []
    worker = threading.Thread(target=lambda: result.append(chat.ask("Inspect video")))
    worker.start()
    assert started.wait(2)
    cancelled.set()
    access.commands.stop()
    worker.join(2)
    assert not worker.is_alive()
    assert result == [None]
    cancelled.clear()
    assert chat.ask("Continue") == "Ready for another request."
    assert not access.commands.stopped
    chat.close()


def test_chat_reuses_review_index_without_sharing_decoder(video, monkeypatch):
    from changes import Change
    from media import Media
    from video_tools import ReviewIndex

    index = ReviewIndex()
    cancelled = Event()
    access = VideoTools(video, Commands(), cancelled, index=index)
    cancelled.set()
    with pytest.raises(RuntimeError, match="cancelled"):
        index.wait(index.times, cancelled)
    cancelled.clear()
    review = Media(video)
    index.times.set_result(tuple(review.times))
    index.changes.set_result((Change(15, 0.5, 1.0, 1.0),))
    monkeypatch.setattr("video_tools.scan", lambda *args: pytest.fail("duplicate scan"))
    original = access.commands.output

    def no_probe(command, *args, **kwargs):
        assert command[0] != "ffprobe"
        return original(command, *args, **kwargs)

    monkeypatch.setattr(access.commands, "output", no_probe)
    page, _ = access.execute({"mode": "changes"})
    assert json.loads(page)["returned_indices"] == [0, 15]
    assert access.media is not review and access.media.cache is not review.cache
    assert access.media.times == review.times
