# openports

List every listening TCP/UDP port on the machine with the process that owns
it, the full command line, its docker container / systemd service, and whether
the socket is bound publicly (`0.0.0.0` / `::`). Like `lsof -i`, but useful.

```sh
openports            # everything listening
openports 801        # filter by port, proto, address, cmdline, container, or service
openports --all      # include bound UDP sockets
```

From the dotfiles root you can also run `.venv/bin/python -m tools.openports`.

Install as a global command (re-run after adding new tools to the root
`pyproject.toml`):

```sh
uv tool install --editable .
```

Implementation notes:

- Parses `/proc/net/{tcp,tcp6,udp,udp6}` directly for listening sockets and
  maps socket inodes to PIDs via `/proc/*/fd`. Ownership is re-verified right
  before labeling, so a pid that exits/recycles between scans is reported as
  not-visible rather than misattributed.
- TCP shows only `TCP_LISTEN` sockets; UDP shows every state except `00`
  (unused), since connected UDP sockets can still hold a bound port.
- Well-known ports get their IANA service name (`ssh`, `bootpc`) in a
  dedicated column via `socket.getservbyport`, and filters match service
  names too. Unknown names stay blank for now (a future probe tool could
  guess the protocol).
- Public binds (`0.0.0.0` / `::`) are shown by color on the BIND address
  (bold warning color) instead of a separate exposure column.
- Owners invisible to your uid are labeled honestly
  (`owner not visible - other user's process?`), since the fd scan cannot
  distinguish other users' processes from kernel-owned sockets.
- Container names come from a single `docker ps --no-trunc` (ids are matched
  against cgroup paths); service names come from the process cgroup
  (e.g. `[rag.service]`).
- Rows bound to `0.0.0.0` / `::` are flagged `PUBLIC`, with a summary count.
- Rendering uses rich and the shared `wes_package` palette.
- Keep helper names distinct from module-level names in other rc.d files —
  xonsh shares one context across all of `rc.d/` (that was a real bug once:
  `_docker_containers` in packages-hardware.xsh clobbered a same-named
  function; hence `_docker_name_map` here).
