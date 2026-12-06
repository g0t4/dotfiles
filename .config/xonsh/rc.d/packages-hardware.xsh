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

    columns = shutil.get_terminal_size().columns or 80
    stream = stdout if (stdout and stdout.isatty()) else sys.stdout
    console = Console(file=stream, width=columns)

    # Palette classes to match the rest of Wes's theme.
    colors = load_palette()
    pid_style = f"bold {colors['number']}"
    mem_style = f"bold {colors['function']}"
    text_style = colors["text"]
    comment_style = f"dim {colors['comment']}"

    # Header aligned to rows: PID @ 0, MEM @ 8, args @ 19.
    header = Text()
    header.append("PID", style=pid_style)
    header.append(" " * 5)  # to col 8
    header.append("MEM", style=mem_style)
    header.append(" " * 8)  # to col 19
    header.append("GPU PROC / ARGS", style=text_style)
    console.print(header)

    body_width = columns - (6 + 2 + 9) - 2  # pid + gap + mem + gap
    for pid, mem, proc in rows:
        lines = textwrap.wrap(proc, width=body_width) or [""]
        row = Text()
        row.append(f"{pid:>6}", style=pid_style)
        row.append("  ")
        row.append(f"{mem:>9}", style=mem_style)
        row.append("  ")
        row.append(lines[0], style=text_style)
        for line in lines[1:]:
            row.append(chr(10))
            row.append("    ↳ ", style=comment_style)
            row.append(line, style=comment_style)
        console.print(row)
    return 0

aliases["nsfull"] = nvidia_smi_full

abbr("nsfa", "nsfull %", cursor_marker="%")  # nsfull with grep filter

abbr("ns", "nsfull")  # override fish nvidia-smi to nsfull (full cmdline + args)
