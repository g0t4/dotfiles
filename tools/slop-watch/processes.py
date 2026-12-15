"""One macOS process snapshot. psutil can't read root-owned fseventsd CPU here."""

from collections import deque
import os
import subprocess
import time

import watch_rot

SELF = os.getpid()
# Each pair is (percent of a core, seconds). Allow small dips below one full core.
DEFAULT_RULES = ((98, 180),)
CPU_LIMITS = {
    "fseventsd": ((50, 120),),
    **{name: DEFAULT_RULES + rules for name, rules in watch_rot.CPU_RULES.items()},
}
GROWTH_MIB = {}


def parse_ps(output):
    result = {}
    for line in output.splitlines():
        fields = line.split(None, 8)
        if len(fields) != 9:
            continue
        pid, *started, clock, rss, name = fields
        minutes, seconds = clock.split(":")
        key = int(pid), " ".join(started), name
        result[key] = (int(minutes) * 60 + float(seconds), int(rss) / 1024)
    if not result:
        raise ValueError("No process counters returned")
    return result


def snapshot():
    return parse_ps(
        subprocess.check_output(
            ["/bin/ps", "-Aco", "pid=,lstart=,time=,rss=,comm="],
            env=dict(os.environ, LC_ALL="C"),
            text=True,
            errors="replace",
            timeout=10,
        )
    )


def growing(samples, minimum):
    if len(samples) < 31 or samples[-1] - samples[0] < minimum:
        return False
    points = list(samples)[::5]
    return sum(b > a for a, b in zip(points, points[1:])) >= 5


class Processes:
    def __init__(self):
        self.previous = {}
        self.last = self.memory_at = None
        self.memory = {}
        self.hot = {}
        self.recent = deque(maxlen=15)

    def __call__(self):
        return self.measure(snapshot(), time.time())

    def measure(self, rows, now):
        dt = now - self.last if self.last is not None else 0
        if not 0 < dt <= 50:
            self.__init__()
        alerts, rates, hot = {}, {}, {}
        memory_due = self.memory_at is None or now - self.memory_at >= 60
        self.memory = {k: v for k, v in self.memory.items() if k in rows}
        for key, (seconds, rss) in rows.items():
            pid, _, name = key
            label = f"{name} [{pid}]"
            if memory_due:
                if key not in self.memory:
                    self.memory[key] = deque(maxlen=31)
                self.memory[key].append(rss)
            samples = self.memory.get(key)
            if samples and growing(samples, GROWTH_MIB.get(name, 1024)):
                alerts[f"rss:{key}"] = (
                    f"{label} RSS grew {samples[-1] - samples[0]:.0f} MiB in ~30 min, now {rss:.0f} MiB"
                )
            if key not in self.previous:
                continue
            cpu = (seconds - self.previous[key][0]) * 100 / dt
            rates[key] = cpu
            rules = ((2, 120),) if pid == SELF else CPU_LIMITS.get(name, DEFAULT_RULES)
            for limit, duration in rules:
                if cpu < limit:
                    continue
                timer = key, limit
                hot[timer] = self.hot.get(timer, 0) + dt
                if hot[timer] >= duration:
                    prefix = "Watch Rot · " if name in watch_rot.CPU_RULES else ""
                    alerts.setdefault(
                        f"cpu:{key}",
                        f"{prefix}{label} CPU ≥{limit}% for {int(hot[timer] // 60)}+ min · now {cpu:.1f}%",
                    )
        if memory_due:
            self.memory_at = now
        self.previous, self.last, self.hot = rows, now, hot
        top = {
            f"{k[2]} [{k[0]}]": round(rates[k], 1)
            for k in sorted(rates, key=rates.get, reverse=True)[:6]
        }
        self.recent.append(
            dict(at=int(now), cpu=top, watch_rot=watch_rot.context(rates))
        )
        return alerts, dict(processes=len(rows), recent=list(self.recent))
