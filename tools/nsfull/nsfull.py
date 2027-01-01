"""nsfull: nvidia-smi's process listing grouped by GPU, with full cmdline + args."""

import shutil
import subprocess
import sys
import time

from rich.console import Console
from rich.table import Table
from rich.text import Text
from wes.syntax import load_palette
from wes.printing.tree_wrapper import TreeWrapper

from tools.nvidia_gpu_processes import (
    BACKEND_BASALT,
    highlight_cmdline,
    parse_process,
)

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


def _gpu_header_and_vram(dev, colors):
    """Return ``(GPU header, VRAM line)`` rich Text pair for one device."""
    total, used = dev["total_mib"], dev["used_mib"]
    pct = (used / total * 100) if total else 0

    head = Text()
    head.append(f"GPU {dev['index']}", style=f"bold {colors['number']}")
    head.append(" · ", style=colors["operator"])
    head.append(dev["name"], style=colors["type"])

    free = total - used
    vram = Text()
    vram.append("VRAM ", style=colors["comment"])
    vram.append(f"{_fmt_mib(used)}", style=f"bold {colors['func']}")
    vram.append(f" / {_fmt_mib(total)} ", style=colors["text"])
    vram.append(f"({pct:.0f}%)", style=colors["comment"])
    if free:
        vram.append(" · ", style=colors["operator"])
        vram.append(f"{_fmt_mib(free)} free", style=colors["text"])
    return head, vram


def _basalt_ancestor_info(pid):
    """Walk the PPID chain from a basalt engine child to its serve.server ancestor.

    Basalt's GPU-holding engine process carries no --alias/--host/--port; the
    ``python -m serve.server`` ancestor holds them.  Returns ``(model, host, port)``
    from that ancestor's cmdline, or ``(None, None, None)`` if it isn't found.
    """
    seen = set()
    cur, depth = pid, 0
    while depth < 8:
        try:
            with open(f"/proc/{cur}/status") as f:
                cur = int(next(l for l in f if l.startswith("PPid:")).split()[-1])
        except Exception:
            return None
        if cur <= 1 or cur in seen:
            return None
        seen.add(cur)
        try:
            with open(f"/proc/{cur}/cmdline") as f:
                cmd = f.read().replace("\0", " ").strip()
        except Exception:
            continue
        if "serve.server" not in cmd:
            continue
        info, _ = parse_process(cmd)
        if info["backend"] == BACKEND_BASALT and (info["model"] or info["host"] or info["port"]):
            return info["model"], info["host"], info["port"]
    return None


def _fmt_mib(n):
    """Format a MiB count as a human-readable amount (MiB or GiB)."""
    if n >= 1024:
        return f"{n / 1024:.1f} GiB"
    return f"{n} MiB"


def _service_name(pid):
    """Return the owning systemd unit or container name for a PID, or None.

    Reads ``/proc/<pid>/cgroup``.  A systemd unit (``.../app.slice/rag.service``
    → ``rag.service``) is returned directly.  A docker scope
    (``.../docker-<id>.scope``) is resolved to the container name via
    ``docker ps``.  Used to correlate a process with the service that owns it
    when the cmdline alone gives no hint (e.g. ``python -m inference.server`` or
    a ``vllm`` container whose ``EngineCore`` child is renamed to just
    ``VLLM::EngineCore``).
    """
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            cgroups = f.read()
    except Exception:
        return None
    for line in cgroups.splitlines():
        unit = line.rsplit("/", 1)[-1].strip()
        if unit.endswith(".service"):
            return unit
        if unit.startswith("docker-") and unit.endswith(".scope"):
            return _docker_container_map().get(
                unit[len("docker-"):-len(".scope")]
            )
    return None


# Cache ``docker ps`` container id -> name so we don't shell out per process.
_docker_containers = None
_docker_containers_at = 0.0


def _docker_container_map():
    """Return ``{full container id: container name}`` (cached briefly).

    The cgroup of every process in a container embeds the container's full id
    (``docker-<id>.scope``), so a single ``docker ps --no-trunc`` lets us name
    any container process without per-pid ``docker inspect``.  Returns an empty
    dict on any failure so ``_service_name`` just reports ``n/a``.
    """
    global _docker_containers, _docker_containers_at
    now = time.time()
    if _docker_containers is not None and now - _docker_containers_at < 5:
        return _docker_containers
    containers = {}
    try:
        out = subprocess.run(
            ["docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        for line in out.splitlines():
            cid, _, name = line.partition(" ")
            if cid:
                containers[cid] = name.strip()
    except Exception:
        pass
    _docker_containers = containers
    _docker_containers_at = now
    return containers


# Cache ``docker ps`` container name -> published host port(s).
_docker_ports = None
_docker_ports_at = 0.0


def _docker_container_ports():
    """Return ``{container name: [host port, ...]}`` (cached briefly).

    Docker containers never expose ``--host``/``--port`` in the process cmdline,
    so vLLM (and other containerised backends) come up with ``port: n/a`` in
    ``nsfull --short``.  A single ``docker ps`` lets us map a container name to
    its published host ports (``0.0.0.0:8017->8000/tcp`` → ``8017``).  Returns an
    empty dict on any failure.
    """
    global _docker_ports, _docker_ports_at
    now = time.time()
    if _docker_ports is not None and now - _docker_ports_at < 5:
        return _docker_ports
    ports = {}
    try:
        out = subprocess.run(
            ["docker", "ps", "--no-trunc", "--format", "{{.Names}} {{.Ports}}"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        for line in out.splitlines():
            name, _, published = line.partition(" ")
            found = []
            for mapping in published.split(","):
                m = re.search(r":(\d+)->\d+/", mapping.strip())
                if m:
                    found.append(int(m.group(1)))
            if found:
                ports[name.strip()] = list(dict.fromkeys(found))
    except Exception:
        pass
    _docker_ports = ports
    _docker_ports_at = now
    return ports


def _proc_text(proc, colors):
    """Return a rich Text for a cmdline with extracted fields highlighted."""
    _, spans = parse_process(proc)
    if not spans:
        return proc
    field_style = {
        "backend": f"bold {colors['keyword']}",
        "model": f"bold {colors['string']}",
        "host": f"bold {colors['number']}",
        "port": f"bold {colors['number']}",
    }
    # The backend span covers the full path (e.g. /usr/local/bin/vllm); color
    # only the basename so the path stays plain and just "vllm" pops out.
    adjusted = []
    for start, end, field in spans:
        if field == "backend":
            base_idx = proc[start:end].rfind("/")
            if base_idx != -1:
                start += base_idx + 1
        adjusted.append((start, end, field))
    return highlight_cmdline(Text(proc), adjusted, field_style)


def nvidia_smi_full(args, stdin=None, stdout=None, stderr=None):
    """nvidia-smi's process listing grouped by GPU, with full cmdline + args."""
    def _mib(s):
        try:
            return int(s.split()[0])
        except Exception:
            return 0

    short = "--short" in args
    args = [a for a in args if a != "--short"]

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
        rows.append((_mib(mem), pid, proc, uuid))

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
    pid_style = f"bold {colors['number']}"
    mem_style = f"bold {colors['func']}"
    text_style = colors["text"]

    if short:
        ports_by_container = _docker_container_ports()
        for uuid in shown:
            dev = devices[uuid]
            head, vram = _gpu_header_and_vram(dev, colors)
            # Short view renders each GPU as a standalone section at full
            # width; nesting the table in a tree would narrow the MODEL
            # column and mangle long model names.
            console.print(head)
            console.print(vram)

            if not dev["procs"]:
                console.print("(no compute processes)")
            else:
                summary = Table(box=None, show_edge=False, show_header=True,
                                header_style="bold", pad_edge=False, padding=(0, 2))
                summary.add_column("PID", justify="right", style=pid_style, no_wrap=True)
                summary.add_column("MODEL", style=f"bold {colors['string']}", overflow="fold")
                summary.add_column("BACKEND", style=f"bold {colors['keyword']}", no_wrap=True)
                summary.add_column("HOST", style=text_style, no_wrap=True)
                summary.add_column("PORT", style=text_style, no_wrap=True)
                summary.add_column("SERVICE", style=text_style, no_wrap=True)
                for pid, _, proc in dev["procs"]:
                    info, _ = parse_process(proc)
                    # A basalt engine child carries only --model; its
                    # serve.server ancestor holds the alias/host/port.
                    if info["backend"] == BACKEND_BASALT and (not info["model"] or info["model"].endswith(".basalt")):
                        ancestor = _basalt_ancestor_info(pid)
                        if ancestor:
                            a_model, a_host, a_port = ancestor
                            if a_model:
                                info = dict(info, model=a_model)
                            if a_host and not info["host"]:
                                info = dict(info, host=a_host)
                            if a_port and not info["port"]:
                                info = dict(info, port=a_port)
                    na = colors["comment"]
                    model = info["model"] or "n/a"
                    backend = info["backend"] or "n/a"
                    host = info["host"] or "n/a"
                    port = info["port"] or "n/a"
                    service = _service_name(pid) or "n/a"
                    # Containerised backends (e.g. vllm) have no --port on the
                    # cmdline; fall back to the docker-published host port.
                    docker = ports_by_container.get(service)
                    if docker and port == "n/a":
                        port = ", ".join(map(str, docker))
                    summary.add_row(
                        pid,
                        Text(model, style=f"bold {colors['string']}" if info["model"] else na),
                        Text(backend, style=f"bold {colors['keyword']}" if info["backend"] else na),
                        Text(host, style=text_style if info["host"] else na),
                        Text(port, style=text_style if port != "n/a" else na),
                        Text(service, style=text_style if service != "n/a" else na),
                    )
                console.print(summary)
            console.print()
        return 0

    root = TreeWrapper.hidden_root()

    for uuid in shown:
        dev = devices[uuid]
        # GPU header and VRAM usage line.
        head, vram = _gpu_header_and_vram(dev, colors)
        gpu = root.add(head)
        gpu.add(vram)

        if not dev["procs"]:
            gpu.add_no_markup("(no compute processes)")
        else:
            # Process table: borderless, continuation lines wrap under the
            # GPU PROC / ARGS column (replacing the old explicit "↳" arrow).
            table = Table(box=None, show_edge=False, show_header=True,
                          header_style="bold", pad_edge=False, padding=(0, 2))
            table.add_column("PID", justify="right", style=pid_style, no_wrap=True)
            table.add_column("VRAM", justify="right", style=mem_style, no_wrap=True)
            table.add_column("SERVICE", style=text_style, no_wrap=True)
            table.add_column("GPU PROC / ARGS", style=text_style, overflow="fold")
            for pid, mem, proc in dev["procs"]:
                service = _service_name(pid) or "n/a"
                table.add_row(
                    pid,
                    _fmt_mib(mem),
                    Text(service, style=text_style if service != "n/a" else colors["comment"]),
                    _proc_text(proc, colors),
                )
            gpu.add(table)

        root.blank_line()

    console.print(root)
    return 0



def main():
    """Console-script entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="nsfull",
        description="nvidia-smi's process listing grouped by GPU, with full "
                    "cmdline + args.",
    )
    parser.add_argument("--short", action="store_true",
                        help="compact per-GPU summary table")
    parser.add_argument("filter", nargs="*",
                        help="substring filter on the process cmdline")
    ns = parser.parse_args()
    args = list(ns.filter) + (["--short"] if ns.short else [])
    return nvidia_smi_full(args)


if __name__ == "__main__":
    raise SystemExit(main())
