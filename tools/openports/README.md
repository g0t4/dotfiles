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
  maps socket inodes to PIDs via `/proc/*/fd`.
- Container names come from a single `docker ps --no-trunc` (ids are matched
  against cgroup paths); service names come from the process cgroup
  (e.g. `[rag.service]`).
- Rows bound to `0.0.0.0` / `::` are flagged `PUBLIC`, with a summary count.
- Rendering uses rich and the shared `wes_package` palette.
- Keep helper names distinct from module-level names in other rc.d files —
  xonsh shares one context across all of `rc.d/` (that was a real bug once:
  `_docker_containers` in packages-hardware.xsh clobbered a same-named
  function; hence `_docker_name_map` here).
