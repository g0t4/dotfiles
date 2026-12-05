"""Measure Neovim startup from the current working directory."""

from __future__ import annotations

import argparse
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import tempfile
import termios
import time
import tty
import uuid


BRIDGE = (
    Path(__file__).resolve().parent
    / "wes_package/wes/syntax/neovim_highlight.lua"
)
SAFE_EXIT = (
    "lua vim.o.shadafile = 'NONE'; "
    "vim.api.nvim_clear_autocmds({group = "
    "vim.api.nvim_create_augroup('SaveSessionOnQuit', {clear = true})})"
)
TERMINAL_REPLIES = {
    b"\x1b]11;?\x07": b"\x1b]11;rgb:1f1f/2222/2929\x07",
    b"\x1b[5n": b"\x1b[0n",
    b"\x1b[c": b"\x1b[?1;2c",
    b"\x1b[>c": b"\x1b[>0;397;0c",
    b"\x1b[?u": b"\x1b[?0u",
}
SOURCE_TIMING = re.compile(r"^([\d.]+)\s+([\d.]+)\s+([\d.]+): (.+)$")


def first_edit(command, delay, timeout):
    marker = f"WesProbe{uuid.uuid4().hex[:10]}".encode()
    size = shutil.get_terminal_size((145, 45))
    started = time.monotonic()
    pid, fd = pty.fork()
    if pid == 0:
        try:
            tty.setraw(0)
            dimensions = struct.pack("HHHH", size.lines, size.columns, 0, 0)
            fcntl.ioctl(0, termios.TIOCSWINSZ, dimensions)
            os.execv(command[0], command)
        except OSError as error:
            os.write(2, str(error).encode())
            os._exit(1)

    sent = None
    previous = b""
    screen_started = False
    deadline = started + timeout
    try:
        while (now := time.monotonic()) < deadline:
            if sent is None and screen_started and now >= started + delay:
                os.write(fd, b"i" + marker)
                sent = now
            wake_at = deadline
            if sent is None and screen_started:
                wake_at = min(wake_at, started + delay)
            if not select.select([fd], [], [], max(0, wake_at - now))[0]:
                continue
            try:
                chunk = os.read(fd, 65536)
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                chunk = b""
            if not chunk:
                raise RuntimeError("Neovim exited before displaying the probe text")
            output = previous + chunk
            for query, reply in TERMINAL_REPLIES.items():
                if output.find(query, max(0, len(previous) - len(query) + 1)) >= 0:
                    os.write(fd, reply)
            screen_started |= b"\x1b[?1049h" in output
            if sent is not None and marker in output:
                finished = time.monotonic()
                return (finished - started) * 1000, (finished - sent) * 1000
            previous = output[-64:]
        raise RuntimeError(f"no rendered edit within {timeout:g}s")
    finally:
        # Skip exit hooks, even if startup stalls before SAFE_EXIT runs.
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        os.close(fd)
        os.waitpid(pid, 0)


def headless(command, highlight, timeout):
    request = None
    env = os.environ.copy()
    if highlight:
        env.update(WES_HIGHLIGHT_SCRIPT=str(BRIDGE), WES_HIGHLIGHT_SESSION="0")
        command += ["-c", "lua dofile(vim.env.WES_HIGHLIGHT_SCRIPT)"]
        request = json.dumps({
            "source": "local answer = 42\n",
            "filename": "probe.lua",
            "language": "lua",
            "colors": {},
        })
    started = time.monotonic()
    result = subprocess.run(
        [*command, "-c", "qa!"], input=request, env=env,
        stdin=subprocess.DEVNULL if request is None else None,
        capture_output=True, text=True, timeout=timeout,
    )
    elapsed = (time.monotonic() - started) * 1000
    if result.returncode or result.stderr.strip():
        raise RuntimeError(result.stderr.strip() or f"Neovim exited with {result.returncode}")
    if highlight:
        try:
            response = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise RuntimeError("highlighter did not return JSON") from error
        if response.get("language") != "lua" or not response.get("spans"):
            raise RuntimeError(f"highlighter did not return Lua spans: {response}")
    return elapsed


def read_trace(path, milestone):
    lines = path.read_text().splitlines()
    elapsed = next((float(line.split()[0]) for line in lines if milestone in line), None)
    if elapsed is None:
        raise RuntimeError(f"missing {milestone!r} in {path}")
    costs = [
        (float(match[3]), float(match[2]), match[4])
        for line in lines
        if (match := SOURCE_TIMING.match(line))
    ]
    return elapsed, sorted(costs, reverse=True)#[:10]


def report(label, samples):
    print(f"{label} (ms)  median {statistics.median(samples):.1f}  "
          f"range {min(samples):.1f}–{max(samples):.1f}")


def profile(args, directory):
    modes = ("interactive", "headless") if args.mode == "both" else (args.mode,)
    for mode in modes:
        runs = []
        for index in range(1, args.runs + 1):
            trace = directory / f"{mode}-{index}.log"
            command = [args.nvim, "--startuptime", str(trace), "-n"]
            if args.config:
                command += ["-u", args.config]
            if mode == "interactive":
                command += ["-c", SAFE_EXIT]
                if args.file:
                    command += ["--", args.file]
                elapsed, key_time = first_edit(command, args.delay_ms / 1000, args.timeout)
                milestone, costs = read_trace(trace, "first screen update")
                print(f"interactive {index:2}  first edit {elapsed:7.1f} ms  "
                      f"screen {milestone:7.1f} ms  key to edit {key_time:7.1f} ms", flush=True)
            else:
                elapsed = headless(
                    command + ["--headless", "-i", "NONE"], mode == "highlight", args.timeout,
                )
                milestone, costs = read_trace(trace, "--- NVIM STARTED ---")
                print(f"{mode:11} {index:2}  process {elapsed:7.1f} ms  "
                      f"startup {milestone:7.1f} ms", flush=True)
            runs.append((elapsed, milestone, costs))
        report(f"{mode} wall time", [run[0] for run in runs])
        report(f"{mode} trace milestone", [run[1] for run in runs])
        midpoint = statistics.median(run[0] for run in runs)
        representative = min(runs, key=lambda run: abs(run[0] - midpoint))
        print("Largest script costs in the run closest to the wall-time median")
        for own, total, name in representative[2]:
            print(f"  {own:7.1f} ms self  {total:7.1f} ms total  {name}")
        print()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Interactive runs restore the workspace, type into an in-memory buffer, "
               "and terminate without saving. They use a pseudo-terminal.",
    )
    parser.add_argument(
        "--mode", choices=("both", "interactive", "headless", "highlight"), default="both",
        help="both runs interactive and headless (default); highlight verifies a one-shot Lua bridge response",
    )
    parser.add_argument("--runs", type=int, default=7, help="fresh processes per mode (default: 7)")
    parser.add_argument("--nvim", default="nvim", help="Neovim executable (default: nvim on PATH)")
    parser.add_argument("--config", help="pass an alternate init file or NONE to nvim -u")
    parser.add_argument("--file", type=Path, help="open this existing file for interactive runs")
    parser.add_argument("--delay-ms", type=float, default=0,
                        help="wait at least this long after launch before typing")
    parser.add_argument("--timeout", type=float, default=15, help="seconds allowed per run")
    parser.add_argument("--traces", type=Path, help="retain logs in a new subdirectory of this directory")
    args = parser.parse_args()
    args.nvim = shutil.which(args.nvim)
    if args.nvim is None:
        parser.error("Neovim executable not found")
    if args.runs < 1 or not 0 <= args.delay_ms < args.timeout * 1000 < float("inf"):
        parser.error("use at least one run and a nonnegative delay below the finite timeout")
    if args.file and not args.file.is_file():
        parser.error("--file must be an existing file")
    if args.file and args.mode not in ("both", "interactive"):
        parser.error("--file requires interactive mode")
    try:
        if args.traces:
            args.traces.mkdir(parents=True, exist_ok=True)
            directory = Path(tempfile.mkdtemp(prefix="nvim-startup-", dir=args.traces.resolve()))
            print(f"Traces saved in {directory}", flush=True)
            profile(args, directory)
        else:
            with tempfile.TemporaryDirectory(prefix="nvim-startup-") as directory:
                profile(args, Path(directory))
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
