from collections import deque
import re
import shutil
import subprocess
from pathlib import Path
import time

import psutil


class Resources:
    def __init__(self):
        self.last = None
        self.since = {}

    def __call__(self):
        return self.measure(
            time.time(),
            psutil.disk_io_counters().write_bytes,
            shutil.disk_usage(Path.home()).free,
            psutil.virtual_memory().available,
        )

    def measure(self, now, written, free, available):
        alerts = {}
        if self.last is None or not 0 < now - self.last[0] <= 75:
            self.since.clear()
            self.last = now, written
        start, base = self.last
        rate = max(0, written - base) / max(1, now - start) / 2**20
        self.last = now, written
        for key, condition, duration, message in [
            (
                "writes",
                rate >= 50,
                300,
                f"System writes {rate:.0f} MiB/s sustained for 5+ min",
            ),
            (
                "space",
                free < 15 * 2**30,
                120,
                f"Home volume has {free / 2**30:.1f} GiB free",
            ),
            (
                "memory",
                available < 2**30,
                300,
                f"Low available RAM for 5+ min ({available / 2**20:.0f} MiB)",
            ),
        ]:
            if not condition:
                self.since.pop(key, None)
            elif (
                now - self.since.setdefault(key, start if key == "writes" else now)
                >= duration
            ):
                alerts[key] = message
        return alerts, dict(
            write_mib_s=round(rate, 2),
            free_gib=round(free / 2**30, 1),
            available_gib=round(available / 2**30, 1),
        )


def output(*args):
    return subprocess.check_output(args, text=True, errors="replace", timeout=10)


class Restarts:
    def __init__(self):
        self.pids = {}
        self.changes = {}

    def __call__(self):
        return self.measure(output("/bin/launchctl", "list"), time.time())

    def measure(self, listing, now):
        for line in listing.splitlines():
            fields = line.split(None, 2)
            if len(fields) != 3 or not fields[0].isdigit():
                continue
            pid, _, label = fields
            if label.startswith("application."):
                continue
            old, when = self.pids.get(label, (pid, now))
            if old != pid and now - when <= 600:
                self.changes.setdefault(label, deque()).append(now)
            self.pids[label] = (pid, now)
        self.pids = {k: v for k, v in self.pids.items() if now - v[1] <= 600}
        for changes in self.changes.values():
            while changes and changes[0] <= now - 600:
                changes.popleft()
        self.changes = {k: v for k, v in self.changes.items() if v}
        return {
            k: f"{k} changed PID {len(v)} times in 10 min"
            for k, v in self.changes.items()
            if len(v) >= 5
        }, dict(jobs=len(self.pids))


def sleep_blockers():
    idle = re.search(
        r'"HIDIdleTime" = (\d+)',
        output("/usr/sbin/ioreg", "-c", "IOHIDSystem", "-r", "-d", "1"),
    )
    if not idle:
        raise ValueError("HIDIdleTime unavailable")
    return assertions(output("/usr/bin/pmset", "-g", "assertions"), int(idle[1]) / 1e9)


def assertions(text, idle):
    alerts = {}
    for pid, name, hrs, kind in re.findall(
        r"pid (\d+)\((.+?)\): \[\S+\] (\d+):\d+:\d+ (\w+)", text
    ):
        if (
            idle >= 3600
            and int(hrs) >= 2
            and name != "powerd"
            and kind
            in {
                "PreventSystemSleep",
                "PreventUserIdleSystemSleep",
                "PreventUserIdleDisplaySleep",
                "NoIdleSleepAssertion",
                "NoDisplaySleepAssertion",
            }
        ):
            alerts[f"{pid}:{kind}"] = (
                f"{name} [{pid}] holds {kind} for {hrs}h+, idle {idle / 3600:.1f}h"
            )
    return alerts, dict(idle_minutes=int(idle / 60))
