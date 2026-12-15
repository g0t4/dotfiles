import asyncio
import json
import tempfile
from pathlib import Path

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document

from clanker_voice import PrivateDictation, insert_transcript


class App:
    def __init__(self):
        self.invalidations = 0

    def create_background_task(self, coroutine):
        return asyncio.create_task(coroutine)

    def invalidate(self):
        self.invalidations += 1


async def wait_until(predicate):
    for _ in range(100):
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition was not reached")


def test_private_dictation_inserts_final_text_without_submitting():
    async def scenario():
        with tempfile.TemporaryDirectory(prefix="clanker-voice-", dir="/tmp") as root:
            socket = Path(root) / "voiced.sock"
            commands = []

            async def handle(reader, writer):
                while line := await reader.readline():
                    command = json.loads(line)
                    commands.append(command["type"])
                    if command["type"] == "hello":
                        event = {"type": "hello", "private_dictation": 1}
                    elif command["type"] == "dictation_start":
                        event = {"type": "status", "state": "listening"}
                    else:
                        events = (
                            {
                                "type": "transcription",
                                "text": "spoken words",
                                "final": True,
                            },
                            {"type": "status", "state": "idle"},
                        )
                        for event in events:
                            writer.write((json.dumps(event) + "\n").encode())
                        await writer.drain()
                        continue
                    writer.write((json.dumps(event) + "\n").encode())
                    await writer.drain()

            server = await asyncio.start_unix_server(handle, path=socket)
            async with server:
                voice = PrivateDictation(socket)
                buffer = Buffer(document=Document("before after", cursor_position=6))
                app = App()
                await voice.start(buffer, app)
                await wait_until(lambda: voice.state == "listening")
                await voice.stop()
                await wait_until(lambda: voice.state == "idle")
                await voice.close()

            assert commands == ["hello", "dictation_start", "dictation_stop"]
            assert buffer.text == "before spoken words after"
            assert buffer.cursor_position == len("before spoken words")
            assert app.invalidations > 0

    asyncio.run(scenario())


def test_transcript_spacing_preserves_existing_buffer():
    buffer = Buffer(document=Document("hello world", cursor_position=5))
    insert_transcript(buffer, "  from   voice  ")
    assert buffer.text == "hello from voice world"


def test_cancelled_voice_reader_releases_socket_and_can_start_again():
    async def scenario():
        voice = PrivateDictation()
        voice.app = App()
        voice.state = "listening"
        voice.reader = asyncio.StreamReader()
        voice.finished = asyncio.get_running_loop().create_future()
        voice.read_task = asyncio.create_task(voice._read_events())
        await asyncio.sleep(0)
        await voice.close()
        assert voice.reader is None
        assert voice.finished.done()
        assert voice.state == "idle"

    asyncio.run(scenario())


def test_dictation_before_word_preserves_word_boundary_and_cursor():
    buffer = Buffer(document=Document("world", cursor_position=0))
    insert_transcript(buffer, "hello")
    assert buffer.text == "hello world"
    assert buffer.cursor_position == len("hello")


def test_toolbar_shows_usage_when_status_provider_returns_it():
    voice = PrivateDictation(status=lambda: "12,345 tokens")
    assert voice.toolbar() == [
        ("class:bottom-toolbar", " Shift-F7 private voice  12,345 tokens")
    ]


def test_toolbar_hides_usage_when_status_provider_is_unset_or_empty():
    assert PrivateDictation().toolbar() == [
        ("class:bottom-toolbar", " Shift-F7 private voice")
    ]
    assert PrivateDictation(status=lambda: "").toolbar() == [
        ("class:bottom-toolbar", " Shift-F7 private voice")
    ]
