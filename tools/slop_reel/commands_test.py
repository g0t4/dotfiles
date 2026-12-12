"""Shutdown must close pipes inherited by descendants of subprocess launchers."""

import subprocess
import sys
import threading
import time

import pytest

from commands import Commands


def launcher(marker):
    return [
        sys.executable,
        "-c",
        ("import subprocess,sys; "
        'subprocess.Popen([sys.executable,"-c",'
        '"import time; time.sleep(30)"]); '
        'open(sys.argv[1],"w").write("ready")'),
        str(marker),
    ]


def test_stop_kills_descendants_after_launcher_exits(tmp_path):
    commands = Commands()
    marker = tmp_path / "ready"
    outcomes = []

    def run():
        try:
            outcomes.append(commands.output(launcher(marker), timeout=10))
        except RuntimeError as error:
            outcomes.append(error)

    worker = threading.Thread(target=run)
    worker.start()
    try:
        deadline = time.monotonic() + 3
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert marker.exists()
        with commands.lock:
            process = next(iter(commands.processes))
        process.wait(timeout=2)
        assert worker.is_alive()
        commands.stop()
        worker.join(2)
        assert not worker.is_alive()
        assert len(outcomes) == 1
        assert not commands.processes
        with pytest.raises(RuntimeError, match="cancelled"):
            commands.spawn([sys.executable, "-c", "pass"])
    finally:
        commands.stop()
        worker.join(2)


def test_timeout_also_cleans_up_descendant_pipes(tmp_path):
    commands = Commands()
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            commands.output(launcher(tmp_path / "ready"), timeout=0.5)
        assert not commands.processes
    finally:
        commands.stop()
