---
name: slop-watch
description: Maintain Wes's local macOS Slop Watch login agent, investigate its incidents, tune noisy checks, and add low-overhead monitors or Watch Rot diagnostics for Pip Rot. Use for Slop Watch work in dotfiles.
---

Work in `tools/slop-watch/` in the dotfiles checkout. Read README.md for current
thresholds, evidence limits and recovery commands. The Hammerspoon bookmark and
notification live in `.config/hammerspoon/config/launcher/slop_watch.lua`.

1. Start with `slop-watch history` and `slop-watch status`. Check timestamps and
   launchd PID. Compare cumulative CPU deltas over wall time with the recorded
   samples. One snapshot can't establish a trend. For suspected Pip Rot loops
   see `tools/pip-rot/FSEVENTSD_BUG_REPORT.md`. Correlation alone doesn't
   establish which app is driving fseventsd.
2. Reproduce with recorded or synthetic inputs first. For a new check add a
   callable returning `({stable_key: message}, JSON_details)` and register
   `name: (seconds, callable)` in daemon.py checks(). Return the full active set
   each time. Raise on missing evidence so a failed poll preserves open alerts.
   Use stable process identities including start time. Keep history bounded.
3. Reuse the shared process snapshot. Put Pip Rot specifics in watch_rot.py.
   Keep tuning in Python. Give subprocesses timeouts, avoid shell strings and
   don't monitor directories via recursive watches. Measure child CPU too.
   Avoid full command lines, log content and credentials in incident files.
4. Put synthetic tests beside the module in *_test.py. Exercise threshold,
   sustained duration, recovery, sleep gaps, and any PID reuse or file changes.
   Run the README checks and verify live inputs before reloading the agent.
   Confirm fresh samples, CLI and Hammerspoon delivery when applicable.
5. Keep monitoring read-only toward observed files. File actions require an
   explicit confirmation per path, identity and open-file checks. Never clear
   an incident by destroying or truncating someone's data. Use temporary
   fixtures and mock Trash for tests.
