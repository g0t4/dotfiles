"""openports: lsof-style listening-port table that tells you *what* owns each port.

Like ``nsfull`` but for the network instead of the GPUs: parse
``/proc/net/{tcp,tcp6,udp,udp6}`` for listening sockets, map inodes to owning
PIDs via ``/proc/*/fd``, then enrich each owner with the process cmdline,
container name (single ``docker ps``), service name (systemd unit from cgroup),
and whether the socket is bound publicly (0.0.0.0 / ::).
"""

import os
import re
import shutil
import socket
import subprocess
import sys

from rich.console import Console
from rich.table import Table
from rich.text import Text
from wes.syntax import load_palette


def _read_net_file(path, proto):
    """Parse one /proc/net file; yield dicts for listening socket lines.

    TCP keeps only TCP_LISTEN (0A) rows.  UDP keeps every non-zero state:
    07 is an unconnected (bound) listener, but connected UDP sockets and
    other states can still hold a bound local port worth showing.
    """
    try:
        with open(path) as f:
            next(f)  # header
            for line in f:
                parts = line.split()
                if len(parts) < 10:
                    continue
                state = parts[3]
                if proto.startswith("tcp"):
                    if state != "0A":  # TCP_LISTEN
                        continue
                elif state == "00":  # UDP unused: nothing bound there
                    continue
                laddr, _, lport = parts[1].rpartition(":")
                yield {
                    "proto": proto,
                    "laddr": laddr,
                    "lport": int(lport, 16),
                    "inode": parts[9],
                }
    except OSError:
        pass


def _inode_to_pids():
    """Return ``{socket inode: pid}`` by scanning all process fds.

    Only inodes we actually see are recorded, so the returned map drives a
    targeted verification pass (see ``_verify_owner``) instead of trusting
    a snapshot that may be stale by display time.
    """
    mapping = {}
    pids = [os.getpid()]
    try:
        pids += [int(p) for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        pass
    for pid in pids:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(f"{fd_dir}/{fd}")
            except OSError:
                continue
            if target.startswith("socket:["):
                mapping[target[8:-1]] = pid
    return mapping


def _fd_owns_inode(pid, inode):
    """True if PID currently holds a fd for the given socket inode.

    Guards against TOCTOU: the inode->pid scan and this check happen at
    different instants, so the pid may have exited and been recycled by the
    time we read its cmdline.  Re-confirming the inode here keeps a
    confidently-wrong owner label from appearing.
    """
    fd_dir = f"/proc/{pid}/fd"
    try:
        fds = os.listdir(fd_dir)
    except OSError:
        return False
    for fd in fds:
        try:
            target = os.readlink(f"{fd_dir}/{fd}")
        except OSError:
            continue
        if target == f"socket:[{inode}]":
            return True
    return False


def _service_name(port, proto):
    """IANA service name for a well-known port (e.g. 22 -> 'ssh'), else ""."""
    try:
        name = socket.getservbyport(port, proto.split("6")[0])
    except (OSError, ValueError):
        return ""
    return name if name != proto.split("6")[0] else ""


def _decode_hex_ip(hex_str, v6):
    """Decode a /proc hex-encoded address into a displayable IP string."""
    raw = bytes.fromhex(hex_str)
    if not v6:
        return socket.inet_ntop(socket.AF_INET, raw[::-1])
    # IPv6: 16 bytes stored as four 32-bit words, each little-endian.
    return socket.inet_ntop(
        socket.AF_INET6, b"".join(raw[i:i + 4][::-1] for i in range(0, 16, 4)))


def _docker_name_map():
    """Cached ``{container id: name}`` from a single docker ps (empty on failure)."""
    containers = {}
    try:
        out = subprocess.run(
            ["docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}}"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        for line in out.splitlines():
            cid, _, name = line.partition(" ")
            if cid:
                containers[cid.strip()] = name.strip()
    except Exception:
        pass
    return containers


def _owner_info(pid, containers):
    """Return ``(cmdline, container, service)`` for a PID."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmd = f.read().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        cmd = ""

    container = ""
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            for line in f:
                # docker/podman embed the full container id in the cgroup path
                m = re.search(r"docker-([0-9a-f]{64})", line)
                if m:
                    container = containers.get(m.group(1), m.group(1)[:12])
                    break
                m = re.search(r"/(docker|crio|podman)[-/]([0-9a-f]{12,64})", line)
                if m:
                    container = containers.get(m.group(2), m.group(2)[:12])
                    break
    except OSError:
        pass

    service = ""
    if not container:
        # systemd services: cgroup names the unit, e.g. .../sshd.service
        try:
            with open(f"/proc/{pid}/cgroup") as f:
                for line in f:
                    m = re.search(r"/([A-Za-z0-9@._-]+\.(?:service|socket|scope))$", line.strip())
                    if m:
                        service = m.group(1)
                        break
        except OSError:
            pass

    return cmd, container, service


def openports(args=None, stdin=None, stdout=None, stderr=None):
    """List every listening TCP/UDP port with owner, container, and exposure."""
    show_all = "--all" in args or "-a" in args
    filter_args = [a for a in args if a not in ("--all", "-a")]

    sockets = []
    for name, proto in [("tcp", "tcp"), ("tcp6", "tcp6"), ("udp", "udp"), ("udp6", "udp6")]:
        for sock in _read_net_file(f"/proc/net/{name}", proto):
            sockets.append(sock)

    if not sockets:
        print("openports: no listening sockets found (is /proc/net available?)", file=sys.stderr)
        return 1

    inode_map = _inode_to_pids()
    containers = _docker_name_map()

    rows = []  # (lport, proto, display_addr, pid, cmd, container, service, public)
    for sock in sockets:
        addr = _decode_hex_ip(sock["laddr"], sock["proto"].endswith("6"))
        public = addr in ("0.0.0.0", "::")
        inode = sock["inode"]
        pid = inode_map.get(inode)
        if pid and not _fd_owns_inode(pid, inode):
            pid = None  # pid exited/recycled between scans; do not guess
        cmd = container = service = ""
        if pid:
            cmd, container, service = _owner_info(pid, containers)
        rows.append((sock["lport"], sock["proto"], addr, pid,
                     cmd, container, service, public))

    # Dedup: the same inode can appear in both ipv4-mapped and v6 forms.
    seen = set()
    unique = []
    for row in sorted(rows, key=lambda r: (r[0], r[1], r[2])):
        key = (row[0], row[1], row[3], row[4])
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    rows = unique

    if filter_args:
        pattern = " ".join(filter_args).lower()
        rows = [r for r in rows
                if pattern in str(r[0]) or pattern in r[1]
                or pattern in r[2].lower() or pattern in r[4].lower()
                or pattern in r[5].lower() or pattern in r[6].lower()
                or pattern in _service_name(r[0], r[1])]

    colors = load_palette()
    columns = shutil.get_terminal_size().columns or 80
    console = Console(file=stdout if stdout else sys.stdout, width=columns)

    na = colors["comment"]
    warn_style = f"bold {colors['keyword']}"
    table = Table(box=None, show_edge=False, show_header=True,
                  header_style="bold", pad_edge=False, padding=(0, 2))
    table.add_column("PORT", justify="right", no_wrap=True)
    table.add_column("IANA", no_wrap=True)
    table.add_column("PROTO", no_wrap=True)
    table.add_column("BIND", no_wrap=True)
    table.add_column("PID", justify="right", no_wrap=True)
    table.add_column("OWNER / CMDLINE", overflow="fold")

    for lport, proto, addr, pid, cmd, container, service, public in rows:
        pid_style = f"bold {colors['number']}"
        proto_style = f"bold {colors['keyword']}" if proto.startswith("tcp") else colors["string"]
        svc = _service_name(lport, proto)
        # Color the bind address instead of a separate EXPOSURE column:
        # bold warning color for wildcard/public binds, plain otherwise.
        bind_txt = Text(addr, style=warn_style if public else colors["text"])
        owner = Text()
        if pid:
            base = cmd.split(" ")[0].rsplit("/", 1)[-1] if cmd else "?"
            owner.append(f"{base}  ", style=f"bold {colors['string']}")
            if container:
                owner.append(f"[docker:{container}]  ", style=f"bold {colors['func']}")
            if service:
                owner.append(f"[{service}]  ", style=colors["func"])
            owner.append(cmd, style=na)
        else:
            owner.append("(owner not visible - other user's process?)", style=na)
        table.add_row(
            str(lport),
            Text(svc, style=colors["func"]) if svc else Text(""),
            Text(proto, style=proto_style),
            bind_txt,
            Text(str(pid) if pid else "n/a", style=pid_style if pid else na),
            owner,
        )

    console.print(table)
    public_n = sum(1 for r in rows if r[7])
    if public_n:
        console.print(Text(f"{public_n} port(s) bound publicly", style=warn_style))
    else:
        console.print(Text("all listeners bound locally", style=colors["comment"]))
    return 0




def main():
    """Console-script entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="openports",
        description="List listening TCP/UDP ports with owner, container, "
                    "service, and exposure (like lsof -i, but useful).",
    )
    parser.add_argument("filter", nargs="*",
                        help="substring filter on port, proto, address, "
                             "cmdline, container, or service")
    parser.add_argument("-a", "--all", action="store_true",
                        help="include bound UDP sockets")
    ns = parser.parse_args()
    args = list(ns.filter) + (["--all"] if ns.all else [])
    return openports(args)


if __name__ == "__main__":
    raise SystemExit(main())
