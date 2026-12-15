"""slop-watch runs independent Python checks and sends batched incident changes."""

import argparse
import asyncio
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import resource
from pathlib import Path
import subprocess
import time

from files import Files, log_action
from processes import Processes
from system_checks import Resources, Restarts, sleep_blockers

STATE = Path.home() / ".local/state/slop-watch"
STATUS = STATE / "status.json"
EVENTS = STATE / "incidents.jsonl"


def checks():
    return {
        "processes": (20, Processes()),
        "resources": (30, Resources()),
        "services": (30, Restarts()),
        "sleep": (300, sleep_blockers),
        "files": (60, Files()),
    }


class Monitor:
    def __init__(self):
        self.previous_cost = None
        self.polled = set()
        self.status = {}
        self.pending = {}
        self.last_sent = {}
        self.last_batch = 0
        self.failures = {}

    def update(self, name, alerts, details, now):
        self.polled.add(name)
        old = self.status.get(name, {}).get("alerts", {})
        self.status[name] = dict(at=int(now), alerts=alerts, details=details)
        for key in old.keys() - alerts.keys():
            self.pending.pop((name, key), None)
            logging.info(json.dumps(dict(at=int(now), check=name, resolved=key)))
        for key in alerts.keys() - old.keys():
            logging.info(
                json.dumps(
                    dict(
                        at=int(now),
                        check=name,
                        opened=key,
                        message=alerts[key],
                        evidence=details,
                        processes=self.status.get("processes", {}).get("details", {}),
                    )
                )
            )
            if now - self.last_sent.get((name, key), -3600) >= 3600:
                self.pending[name, key] = alerts[key]

    async def poll(self, name, interval, check):
        while True:
            try:
                alerts, details = await asyncio.to_thread(check)
            except Exception as exc:
                count = self.failures.get(name, 0) + 1
                self.failures[name] = count
                previous = self.status.get(name, {"alerts": {}, "details": {}})
                message = f"{name} check failed: {exc}"
                if count == 1:
                    logging.warning(
                        json.dumps(dict(at=int(time.time()), error=message))
                    )
                alerts = dict(previous["alerts"])
                if count >= 3:
                    alerts["error"] = message
                self.update(
                    name, alerts, dict(previous["details"], error=message), time.time()
                )
            else:
                self.failures.pop(name, None)
                self.update(name, alerts, details, time.time())
            await asyncio.sleep(interval)

    def publish(self):
        now = time.time()
        self.last_sent = {k: v for k, v in self.last_sent.items() if now - v < 3600}
        child = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu = time.process_time() + child.ru_utime + child.ru_stime
        elapsed = time.monotonic()
        cost = None
        if self.previous_cost:
            before, used = self.previous_cost
            cost = round(100 * (cpu - used) / max(1, elapsed - before), 2)
        self.previous_cost = elapsed, cpu
        payload = dict(
            interval_cpu_percent_including_children=cost,
            total_cpu_seconds_including_children=round(cpu, 3),
            pid=os.getpid(),
            at=int(now),
            checks=self.status,
            notice=list(self.pending.values()),
        )
        temp = STATUS.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, indent=2))
        temp.replace(STATUS)
        if self.pending and now - self.last_batch >= 300:
            self.last_batch = now
            try:
                subprocess.run(
                    [
                        "/opt/homebrew/bin/hs",
                        "-c",
                        'require("config.launcher.slop_watch").notify()',
                    ],
                    check=True,
                    timeout=8,
                    capture_output=True,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                logging.warning(json.dumps(dict(at=int(now), notify_error=str(exc))))
            else:
                self.last_sent.update(dict.fromkeys(self.pending, now))
                self.pending.clear()

    async def run(self):
        # Persistent oversized files should not alert on every login.
        if STATUS.exists():
            try:
                previous = json.loads(STATUS.read_text())
                files = previous["checks"].get("files")
                if files and not previous.get("notice"):
                    self.status["files"] = files
            except (OSError, ValueError, KeyError):
                pass
        jobs = [
            asyncio.create_task(self.poll(name, *args))
            for name, args in checks().items()
        ]
        for _ in range(30):
            if len(self.polled) == len(jobs):
                break
            await asyncio.sleep(0.5)
        while True:
            for job in jobs:
                if job.done():
                    job.result()
            try:
                self.publish()
            except OSError as exc:
                logging.error(
                    json.dumps(dict(at=int(time.time()), publish_error=str(exc)))
                )
            await asyncio.sleep(60)


def main():
    parser = argparse.ArgumentParser(
        prog="slop-watch",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Inspect the agent
  slop-watch status
  slop-watch history
  launchctl print gui/$(id -u)/com.g0t4.slop-watch

Check live inputs once without notifications
  slop-watch check

Run in foreground with the login agent stopped
  slop-watch run

Review oversized logs
  Open Slop Watch in the Hammerspoon launcher. Select a log for actions.
""",
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="status",
        choices=["status", "history", "check", "run", "roll", "trash"],
    )
    parser.add_argument(
        "target",
        nargs="*",
        help="launcher only: path and observed device:inode for roll/trash",
    )
    args = parser.parse_args()
    os.umask(0o077)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.command == "run":
        import fcntl

        with (STATE / "lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                parser.error("Slop Watch is already running")
            logging.basicConfig(
                level=logging.INFO,
                format="%(message)s",
                handlers=[
                    RotatingFileHandler(EVENTS, maxBytes=2_000_000, backupCount=3)
                ],
            )
            asyncio.run(Monitor().run())
    elif args.command == "check":
        for name, (_, check) in checks().items():
            print(name, *check())
    elif args.command == "history":
        if EVENTS.exists():
            for line in EVENTS.read_text().splitlines()[-30:]:
                event = json.loads(line)
                print(
                    time.ctime(event.pop("at")),
                    event.get("message")
                    or event.get("resolved")
                    and "Resolved " + event["resolved"]
                    or event,
                )
    elif args.command == "status":
        if not STATUS.exists():
            parser.error("No status yet. Check launchctl or wait for the first sample.")
        print(STATUS.read_text())
    else:
        if len(args.target) != 2:
            parser.error("Use the Slop Watch launcher to confirm this action")
        try:
            log_action(args.command, Path(args.target[0]), args.target[1])
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
