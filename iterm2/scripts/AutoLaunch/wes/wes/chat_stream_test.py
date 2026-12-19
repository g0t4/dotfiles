import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessageChunk

import chat_stream

messages = [{"role": "user", "content": "test"}]


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_length_finish_drains_trailing_stats_without_typing_the_trace(self):
        class Model:
            async def astream(self, messages, **kwargs):
                yield AIMessageChunk(content="", additional_kwargs={"reasoning_content": "thinking privately"})
                yield AIMessageChunk(content="  echo ", response_metadata={"backend": "muse-inference"})
                yield AIMessageChunk(content="ok", response_metadata={"finish_reason": "length"})
                yield AIMessageChunk(content="", response_metadata={"raw_chunks": [{
                    "choices": [], "timings": {"cache_n": 10, "prompt_n": 2, "predicted_n": 4},
                    "usage": {"prompt_tokens": 12, "completion_tokens": 4},
                }]})

        sink = AsyncMock()
        service = chat_stream.Service("http://localhost", "test", "local", "ask_lan", 4)
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(chat_stream, "ASK_SHELL_TRACE_DIR", directory),
            patch.object(chat_stream, "get_model", return_value=(Model(), service)),
        ):
            await chat_stream.ask_openai_async_type_response(messages, sink, AsyncMock())
            trace = json.loads(next(Path(directory).glob("*.json")).read_text())
        assert trace["messages"][-1]["content"] == "  echo ok"
        assert trace["messages"][-1]["finish_reason"] == "length"
        assert trace["response"]["stats"]["total_tokens"] == 16
        assert trace["response"]["stats"]["backend"] == "muse-inference"
        assert trace["last_sse"]["choices"] == []
        typed = "".join(call.args[0] for call in sink.await_args_list)
        assert "echo ok" in typed and "increase max_tokens" in typed
        assert "thinking privately" not in typed


async def on_chunk(chunk):
    print(chunk)


async def clear_line():
    pass


async def main():
    await chat_stream.ask_openai_async_type_response(messages, on_chunk, clear_line)


if __name__ == "__main__":
    asyncio.run(main())
