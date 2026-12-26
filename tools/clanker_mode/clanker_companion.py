"""Optional, session-scoped desktop companion. Never serialize agent events."""

import subprocess
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1] / "clanker_stage" / "stage"
CONTROLS = ("on", "off", "answers", "sass", "pause", "flip", "here", "close")


def excerpt(answer):
    text = " ".join(answer.split())
    text = "".join(c for c in text if c.isprintable())
    return text if len(text) <= 96 else text[:95].rstrip() + "…"


class Companion:
    def __init__(self, report):
        self.report = report
        self.process = None
        self.answers = False

    def stop(self):
        process, self.process = self.process, None
        self.answers = False
        if process is None:
            return
        # EOF dismisses the overlay, including when the host shell goes away.
        process.stdin.close()
        try:
            process.wait(timeout=0.75)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    def send(self, cue):
        if self.process is None:
            return
        try:
            self.process.stdin.write((cue + "\n").encode())
        except OSError as error:
            self.stop()
            self.report(f"Clanker Stage disconnected ({error})")

    def control(self, command):
        if command == "off":
            self.stop()
            return
        if command not in CONTROLS:
            self.report("Use /stage " + "|".join(CONTROLS))
            return
        if self.process is None or self.process.poll() is not None:
            self.stop()
            try:
                self.process = subprocess.Popen(
                    [str(STAGE), "companion"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    bufsize=0,
                    start_new_session=True,
                )
            except OSError as error:
                self.report(f"Could not start Clanker Stage ({error})")
                return
        if command == "answers":
            self.answers = not self.answers
            self.report("Desktop answer excerpts " + ("on" if self.answers else "off"))
            if not self.answers:
                self.send("listening")
        elif command != "on":
            self.send(command)

    def observe(self, display):
        def forward(event, payload):
            if event == "thinking":
                self.send("thinking")
            elif event == "tool_start":
                self.send("tool")
            display(event, payload)

        return forward

    def finish(self, answer):
        self.send("answer " + excerpt(answer) if self.answers and answer else "done")
