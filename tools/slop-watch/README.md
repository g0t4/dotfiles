# Slop Watch

Local macOS checks in plain Python. A per-user LaunchAgent starts at GUI login,
keeps one daemon alive and uses background I/O priority. No root access.
No recursive filesystem watches. Check schedules live in `daemon.py`.

## Use it

Press Option+Space and search **Slop Watch** or **Watch Rot**. Click a
notification to open the same chooser. Return selects a row, Escape cancels.
The status and history rows reveal local JSON in Pip Rot.

Select a log for Reveal, Roll Over or Move to Trash. Both changes have a
separate confirmation with Cancel first. Roll Over renames a closed file
with a timestamp. Its producer must create the next log. Trash uses only
`/opt/homebrew/bin/trash -F`. The helper checks the current size, path,
device and inode and refuses symlinks and files seen open by lsof. Close
writers first. Other users' handles may be invisible and a writer can still
race the check. No automatic moves, truncations or deletions.

Inspect live samples and recent incidents from a shell.

```sh
slop-watch status
slop-watch history
slop-watch check
launchctl print gui/$(id -u)/com.g0t4.slop-watch
```

`check` takes a single sample including discovery. Rates require two samples.
Private state lives in `~/.local/state/slop-watch/`. The daemon replaces
status.json roughly every minute. Interval CPU includes finished helper
processes and starts with a null baseline. Expect extra CPU on discovery.
incidents.jsonl rotates at 2 MB with three backups. It records opens and
recoveries with recent top CPU and Watch Rot readings on open. It stores
names and file paths, omitting command lines and file contents. Uncaught
startup errors go to `~/Library/Logs/slop-watch.stderr.log`.

Notifications batch new incidents at most once per five minutes. Resolved
incidents drop out of the queue. A reopened key has a one-hour cooldown
during the same run. Three failed polls open a check error. If Hammerspoon
is down, pending notices retry. Delivery depends on macOS notification settings.

## Initial thresholds

| Check | Trigger |
| --- | --- |
| Process CPU every 20s | ≥98% of one core for 3 min, allowing for sampling jitter |
| fseventsd | ≥50% for 2 min |
| Watch Rot | Pip Rot ≥3% for 10 min, plus the general CPU rule |
| Slop Watch itself | Main process ≥2% for 2 min |
| RSS trend | ≥1 GiB growth over ~30 min, rising in at least five of six 5-minute comparisons |
| Available RAM | Below 1 GiB for 5 min |
| Home volume | Below 15 GiB free for 2 min |
| System writes | ≥50 MiB/s for 5 min from psutil disk counter deltas |
| Login services | Five observed PID changes per launchctl label in 10 min, sampled every 30s, excluding application.* |
| Sleep | pmset sleep or display assertions held for ≥2 hours while HID input has been idle ≥1 hour, excluding powerd |
| Files | Over 100 MB for .log and .jsonl, over 1 GB otherwise, decimal logical sizes |

Process identity includes PID, start time and name. A long sampling gap
resets CPU and memory trends. RSS growth can be legitimate caching.
Service sampling can miss short runs and can catch on-demand launches.
Sleep assertions show requests to stay awake. System writes don't identify
the writer. Watch Rot correlates Pip Rot and fseventsd for investigation.
Check `../pip-rot/FSEVENTSD_BUG_REPORT.md` before blaming either process.

Tune exact process names in `processes.py` and `watch_rot.py`. Tune exact
paths relative to ~/.local in `files.py` LIMITS, using higher byte thresholds.
The sole initial exception is a 100 GiB sparse Podman disk image.
Single-threaded fd scans ~/.local including hidden and ignored files every
30 minutes. Known offenders and direct files in ~/.local/share/devtools
get rechecked every minute. Symlinks aren't followed by fd.

## Maintain it from the dotfiles root

Uses the repo .venv with psutil, ~/.nix-profile/bin/fd, Hammerspoon
with /opt/homebrew/bin/hs and the dotfiles launcher loaded. The installer
validates live inputs, creates ~/.local/bin/slop-watch and registers the agent.

```sh
.venv/bin/python tools/slop-watch/install.py
launchctl kickstart -k gui/$(id -u)/com.g0t4.slop-watch
```

Run focused tests and check the launcher logic.

```sh
.venv/bin/pytest -q tools/slop-watch
.venv/bin/ruff check tools/slop-watch
lua .config/hammerspoon/config/launcher/slop_watch_test.lua
```

Stop and remove startup registration and CLI link, retaining history.

```sh
.venv/bin/python tools/slop-watch/install.py --remove
```
