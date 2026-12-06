"""Package-manager and hardware-inspection abbreviations."""

import platform
import shutil
import subprocess

from wes_packages_hardware import (
    register_wes_packages_hardware,
)


$WATCH_INTERVAL = 0.5
$WATCH_COMMAND = "viddy" if shutil.which("viddy") else "watch"
register_wes_packages_hardware()



def _nvidia_cmdline(pid):
    """Return the full command line for a PID, walking up the PPID chain."""
    try:
        with open(f"/proc/{pid}/cmdline") as f:
            cmd = f.read().replace("\0", " ").strip()
    except Exception:
        return ""
    # vLLM clobbers the EngineCore child's cmdline to its own name (no path);
    # walk up to the parent that actually carries the real args.
    cur, depth = pid, 0
    while depth < 8:
        if cmd and "/" in cmd:
            break
        try:
            with open(f"/proc/{cur}/status") as f:
                cur = int(next(l for l in f if l.startswith("PPid:")).split()[-1])
        except Exception:
            break
        try:
            with open(f"/proc/{cur}/cmdline") as f:
                cmd = f.read().replace("\0", " ").strip()
        except Exception:
            break
        depth += 1
    return cmd


def nvidia_smi_full(args, stdin=None, stdout=None, stderr=None):
    """nvidia-smi's process listing with every process's full cmdline + args."""
    result = subprocess.run(
        [
            "nvidia-smi",
            "--query-compute-apps=pid,process_name,used_memory",
            "--format=csv,noheader",
        ],
        capture_output=True,
        text=True,
    )
    rows = []
    for line in result.stdout.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        pid, mem, name = parts[0], parts[2], parts[1]
        proc = _nvidia_cmdline(int(pid)) or name
        rows.append((pid, mem, proc))

    if args:
        pattern = " ".join(args)
        rows = [(p, m, c) for (p, m, c) in rows if pattern in c]

    print(f"{'PID':>6}  {'MEM':>9}  GPU PROC / ARGS")
    for pid, mem, proc in rows:
        print(f"{pid:>6}  {mem:>9}  {proc}")
    return 0


aliases["nsfull"] = nvidia_smi_full

abbr("nsfa", "nsfull %", cursor_marker="%")  # nsfull with grep filter
