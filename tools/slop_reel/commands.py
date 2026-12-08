"""Own media subprocesses so closing a window stops its background work."""

import os
import plistlib
import subprocess
import sys
from pathlib import Path
from threading import Lock


def apply_bundle_tool_path():
    if getattr(sys, "frozen", None) != "macosx_app":
        return
    # Launch Services can start the bundle without applying LSEnvironment.
    info = Path(os.environ["RESOURCEPATH"]).parent / "Info.plist"
    with info.open("rb") as stream:
        bundle_path = plistlib.load(stream).get("LSEnvironment", {}).get("PATH")
    if not bundle_path:
        return
    paths = [*os.get_exec_path(), *bundle_path.split(os.pathsep)]
    os.environ["PATH"] = os.pathsep.join(dict.fromkeys(paths))


class Commands:
    def __init__(self):
        self.lock = Lock()
        self.processes = set()
        self.stopped = False

    def spawn(self, command, **kwargs):
        with self.lock:
            if self.stopped:
                raise RuntimeError("Media work cancelled")
            process = subprocess.Popen(command, **kwargs)
            self.processes.add(process)
            return process

    def release(self, process):
        with self.lock:
            self.processes.discard(process)

    def output(self, command, timeout=120, env=None):
        process = self.spawn(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env
        )
        try:
            output, error = process.communicate(timeout=timeout)
            if process.returncode:
                raise RuntimeError(
                    error.decode(errors="replace").strip() or "Media command cancelled"
                )
            return output
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            self.release(process)

    def stop(self):
        with self.lock:
            self.stopped = True
            processes = list(self.processes)
        for process in processes:
            try:
                process.kill()
            except ProcessLookupError:
                pass
