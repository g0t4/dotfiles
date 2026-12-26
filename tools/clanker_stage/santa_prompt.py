"""Interactive terminal for Santa Clanker's line-oriented Swift controls."""

import asyncio
import sys

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.validation import Validator

SHORTCUTS = {"p": "pause", "f": "flip", "h": "here", "s": "sass", "c": "close"}
COMMANDS = (*SHORTCUTS.values(), "quit", "q")


def santa_prompt(**io):
    keys = KeyBindings()

    @keys.add(" ")
    def expand(event):
        buffer = event.current_buffer
        command = SHORTCUTS.get(buffer.text.lower())
        if command and buffer.cursor_position == len(buffer.text):
            buffer.text = command
            buffer.cursor_position = len(command)
            buffer.validate_and_handle()
        else:
            buffer.insert_text(" ")

    return PromptSession(
        "🎅 Santa Clanker › ",
        key_bindings=keys,
        completer=WordCompleter(COMMANDS, ignore_case=True),
        complete_while_typing=False,
        validator=Validator.from_callable(
            lambda text: not text.strip() or text.strip().lower() in COMMANDS,
            error_message="Try pause, flip, here, sass, close or quit",
        ),
        validate_while_typing=False,
        **io,
    )


async def control(prompt, writer):
    while True:
        try:
            command = (await prompt.prompt_async()).strip().lower()
        except (KeyboardInterrupt, EOFError):
            command = "quit"
        if not command:
            continue
        writer.write((command + "\n").encode())
        await writer.drain()
        if command in ("quit", "q"):
            return


async def main(binary):
    prompt = santa_prompt()
    print(
        "Space after p/f/h/s/c runs pause/flip/here/sass/close (prop)   ↑↓ history   Tab complete   Ctrl-C quit"
    )
    stage = await asyncio.create_subprocess_exec(
        binary, "santa", stdin=asyncio.subprocess.PIPE
    )
    try:
        async with asyncio.TaskGroup() as tasks:
            controls = tasks.create_task(control(prompt, stage.stdin))
            result = await stage.wait()
            controls.cancel()
        return result
    finally:
        if stage.returncode is None:
            stage.terminate()
            await stage.wait()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1])))
