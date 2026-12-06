"""Package-manager and hardware-inspection abbreviations."""

import platform
import shutil
import subprocess
import sys
import textwrap

from rich.console import Console
from wes.syntax import load_palette
from rich.text import Text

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
    """nvidia-smi's process listing grouped by GPU, with full cmdline + args."""
    def _mib(s):
        try:
            return int(s.split()[0])
        except Exception:
            return 0

    # 1. Per-device info (index, uuid, name, VRAM used/total).
    gpu_out = subprocess.run(
        ["nvidia-smi", "--query-gpu=index,uuid,name,memory.total,memory.used",
         "--format=csv,noheader"],
        capture_output=True, text=True,
    ).stdout
    devices = {}
    order = []
    for line in gpu_out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            continue
        index, uuid, name, total, used = parts[:5]
        devices[uuid] = {"index": index, "name": name,
                         "total_mib": _mib(total), "used_mib": _mib(used),
                         "procs": []}
        order.append(uuid)

    # 2. Compute processes, each tagged with its gpu_uuid.
    app_out = subprocess.run(
        ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory,gpu_uuid",
         "--format=csv,noheader"],
        capture_output=True, text=True,
    ).stdout
    rows = []
    for line in app_out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 4:
            continue
        pid, name, mem, uuid = parts[0], parts[1], parts[2], parts[3]
        proc = _nvidia_cmdline(int(pid)) or name
        rows.append((mem, pid, proc, uuid))

    if args:
        pattern = " ".join(args)
        rows = [r for r in rows if pattern in r[2]]

    for mem, pid, proc, uuid in rows:
        if uuid not in devices:
            devices[uuid] = {"index": "?", "name": uuid,
                             "total_mib": 0, "used_mib": 0, "procs": []}
            order.append(uuid)
        devices[uuid]["procs"].append((pid, mem, proc))

    # When filtering, only show GPUs that actually have matching processes.
    shown = [u for u in order if devices[u]["procs"]] if args else order

    columns = shutil.get_terminal_size().columns or 80
    stream = stdout if (stdout and stdout.isatty()) else sys.stdout
    console = Console(file=stream, width=columns)

    colors = load_palette()
    dev_idx_style = f"bold {colors['number']}"
    dev_name_style = colors["type"]
    sep_style = colors["operator"]
    vram_lab_style = colors["comment"]
    vram_used_style = f"bold {colors['function']}"
    vram_pct_style = colors["comment"]
    pid_style = f"bold {colors['number']}"
    mem_style = f"bold {colors['function']}"
    text_style = colors["text"]
    # Continuation lines: brighter than comment so they're easy to read.
    cont_style = colors["operator"]

    indent = "  "
    proc_col = len(indent) + 6 + 2 + 9 + 2        # indent + pid + gap + mem + gap
    body_width = columns - proc_col - 2

    for uuid in shown:
        dev = devices[uuid]
        total, used = dev["total_mib"], dev["used_mib"]
        pct = (used / total * 100) if total else 0

        # GPU header: index and name/type.
        head = Text()
        head.append(indent, style=text_style)
        head.append(f"GPU {dev['index']}", style=dev_idx_style)
        head.append(" · ", style=sep_style)
        head.append(dev["name"], style=dev_name_style)
        console.print(head)

        # VRAM usage line.
        vram = Text()
        vram.append(indent, style=text_style)
        vram.append("VRAM ", style=vram_lab_style)
        vram.append(f"{used}", style=vram_used_style)
        vram.append(f" / {total} MiB ", style=text_style)
        vram.append(f"({pct:.0f}%)", style=vram_pct_style)
        console.print(vram)

        if not dev["procs"]:
            console.print(Text(indent + "(no compute processes)", style=cont_style))
            console.print()
            continue

        # Column header matching row alignment.
        hdr = Text()
        hdr.append(indent, style=text_style)
        hdr.append("PID", style=pid_style)
        hdr.append(" " * 5)
        hdr.append("MEM", style=mem_style)
        hdr.append(" " * 8)
        hdr.append("GPU PROC / ARGS", style=text_style)
        console.print(hdr)

        for pid, mem, proc in dev["procs"]:
            lines = textwrap.wrap(proc, width=body_width) or [""]
            row = Text()
            row.append(indent, style=text_style)
            row.append(f"{pid:>6}", style=pid_style)
            row.append("  ")
            row.append(f"{mem:>9}", style=mem_style)
            row.append("  ")
            row.append(lines[0], style=text_style)
            for line in lines[1:]:
                row.append(chr(10))
                row.append(indent + "↳ ", style=cont_style)
                row.append(line, style=cont_style)
            console.print(row)
        console.print()
    return 0

aliases["nsfull"] = nvidia_smi_full

abbr("nsfa", "nsfull %", cursor_marker="%")  # nsfull with grep filter

abbr("ns", "nsfull")  # override fish nvidia-smi to nsfull (full cmdline + args)
