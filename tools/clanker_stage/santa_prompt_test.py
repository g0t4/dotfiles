import asyncio

from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from santa_prompt import santa_prompt


def test_shortcuts_submit_full_commands_and_arrows_recall_them():
    async def exercise():
        with create_pipe_input() as keys:
            prompt = santa_prompt(input=keys, output=DummyOutput())

            async def enter(text):
                keys.send_text(text)
                return await asyncio.wait_for(prompt.prompt_async(), timeout=2)

            assert await enter("p ") == "pause"
            assert await enter("f ") == "flip"
            assert await enter("\x1b[A\x1b[A\r") == "pause"
            assert await enter("\x1b[A\x1b[A\x1b[B\r") == "pause"
            assert await enter("s ") == "sass"
            assert await enter("c ") == "close"
            assert await enter("h ") == "here"
            assert await enter("quit\r") == "quit"

    asyncio.run(exercise())
