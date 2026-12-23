"""Disposable real-Xonsh proof for /reload (evals/self-change.md).

Copies the package to a disposable directory, then starts a fresh
`xonsh --no-rc` PTY child whose only Clanker setup points sys.path at the
copy, with no pre-imports and no possible live inference (inference is
disabled at the shared client factories; the proof only drives controls
that never call a model). Edits on disk target the copy, never this
working tree.

Checks: /help documents /reload; /reload succeeds in the sub-REPL; a
syntax error and an import-time exception fail the reload with the
previous behavior intact; fixing the edit reloads cleanly; the argument
guard works; clank --reload works from the main shell.
"""

import os
import pty
import re
import select
import shutil
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PACKAGE = REPO / "tools" / "clanker_mode"


def child_script(copy: Path) -> str:
    """Bootstrap the copy in a --no-rc shell: no model can be reached."""
    return f"""
import os, sys, warnings
os.environ['NO_COLOR'] = '1'
os.environ['TERM'] = 'xterm-256color'
os.environ['PROMPT_TOOLKIT_NO_CPR'] = '1'
sys.path.insert(0, {str(copy)!r})

def _refuse(*a, **k):
    raise AssertionError('live inference attempted during proof')

import wes.ai.models
wes.ai.models.connect = _refuse
from langchain_openai import ChatOpenAI
from langchain_openai_compatible import ChatOpenAICompatible
ChatOpenAI.__init__ = _refuse
ChatOpenAICompatible.__init__ = _refuse

import clanker_mode
clanker_mode.TRACE_DIR = __import__('pathlib').Path({str(copy)!r}) / 'traces'
clanker_mode.SAVED_DIR = clanker_mode.TRACE_DIR / 'saved'
clanker_mode.get_model = _refuse

def _clank(args, stdin=None, stdout=None, stderr=None):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        from clanker_mode import clank as real_clank
    return real_clank(args, stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)

aliases['clank'] = _clank

def _interactive_prompt():
    # The real sub-REPL; the model call is refused by the guards above.
    from clanker_mode import clank as real_clank
    return real_clank([], stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)

from clanker_mode import clank as _real_clank
# One CLI reload from the main shell, before entering the sub-REPL.
_real_clank(['--reload'], stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr)

print('PROOF-READY', os.getpid(), flush=True)
_interactive_prompt()
"""


ANSI = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[=>]|\r")


def clean(data: bytes) -> str:
    return ANSI.sub(b"", data).decode(errors="replace")


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append((name, ok))
        print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

    root = Path(tempfile.mkdtemp(prefix="clanker-reload-proof-"))
    copy = root / "package"
    shutil.copytree(
        PACKAGE, copy,
        ignore=shutil.ignore_patterns(
            "__pycache__", ".venv", ".git", "assets", "*.egg-info",
            "evals", ".pytest_cache",
        ),
    )
    grep_copy = copy / "clanker_grep.py"
    stream_copy = copy / "clanker_stream.py"
    grep_original = grep_copy.read_text()
    stream_original = stream_copy.read_text()
    chunks = []
    dead = []

    def spawn():
        os.chdir(root)
        os.environ.pop("CLANKER_PROFILE", None)
        os.environ["NO_COLOR"] = "1"
        os.environ["TERM"] = "xterm-256color"
        os.environ["PROMPT_TOOLKIT_NO_CPR"] = "1"
        xonsh = PACKAGE / ".venv" / "bin" / "xonsh"
        os.execv(str(xonsh), [str(xonsh), "--no-rc", "-i", "-c", child_script(copy)])

    pid, fd = pty.fork()
    if pid == 0:
        spawn()
        os._exit(1)

    def read_once(timeout=0.3):
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return False
        try:
            data = os.read(fd, 65536)
        except OSError:
            dead.append("child closed the pty")
            return False
        if not data:
            dead.append("child closed the pty")
            return False
        chunks.append(data)
        return True

    def send(line):
        # Wait for the shell to go quiet, then write and drain to quiet.
        def quiet_once(limit=1.0):
            idle = 0.0
            while idle < limit and not dead:
                if read_once(0.2):
                    idle = 0.0
                else:
                    idle += 0.2

        quiet_once()
        try:
            os.write(fd, (line + "\r").encode())
        except OSError as error:
            dead.append(f"write {line!r} failed: {error}")
            return
        quiet_once(limit=2.0)

    try:
        deadline = time.time() + 30
        while time.time() < deadline and not dead:
            if b"PROOF-READY" in b"".join(chunks):
                break
            read_once(0.5)
        if dead:
            print("---- child output before ready ----")
            print(clean(b"".join(chunks)))
        else:
            send("/help")
            send("/reload")
            # A syntax error in a dependency: reported, previous code usable.
            grep_copy.write_text("this is not python(\n" + grep_original)
            send("/reload")
            grep_copy.write_text(grep_original)
            # An import-time exception after a dependency loads.
            stream_copy.write_text(
                'raise RuntimeError("dependency blew up")\n' + stream_original
            )
            send("/reload")
            stream_copy.write_text(stream_original)
            send("/reload")
            send("/reload extra")
            send("/exit")
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass
        shutil.rmtree(root, ignore_errors=True)

    output = clean(b"".join(chunks))
    lines = output.splitlines()

    check("fresh --no-rc process bootstrapped", "PROOF-READY" in output,
          "; ".join(dead))
    check("/help lists /reload",
          any("/reload" in line for line in lines if "Enter a follow-up" in line))
    # Exactly what this proof sends: 1 CLI reload + 3 successful REPL
    # reloads (initial, after the syntax fix, after the import fix).
    reloads = sum("Reloaded" in line for line in lines)
    check("three successful reloads (1 CLI + 2 REPL)", reloads == 3,
          f"({reloads} reports)")
    check("syntax error rejected",
          any("reload failed" in line for line in lines)
          and any("SyntaxError" in line for line in lines))
    check("import-time exception rejected",
          any("dependency blew up" in line for line in lines))
    check("reloads still succeed after failures", reloads == 3)
    check("argument guard", any("takes no arguments" in line for line in lines))

    failed = [name for name, ok in checks if not ok]
    if failed:
        print("---- full output ----")
        print(output)
    print("RESULT:", "PASS" if not failed else f"FAIL {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
