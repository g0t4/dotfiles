# nsfull

nvidia-smi's process listing grouped by GPU, with full cmdline + args. The
compute processes get their backend (llama-server, vllm, sglang, basalt),
model, host, and port extracted from the cmdline, plus the owning systemd
service or docker container name.

```sh
nsfull             # full view: tree with per-GPU process table + args
nsfull --short     # compact per-GPU table: PID, MODEL, BACKEND, HOST, PORT, SERVICE
nsfull llama       # filter rows by cmdline substring
```

From the dotfiles root you can also run `.venv/bin/python -m tools.nsfull`.

Install as a global command (re-run after adding new tools to the root
`pyproject.toml`):

```sh
uv tool install --editable .
```

Implementation notes:

- Cmdline parsing lives in `tools/nvidia_gpu_processes.py` (moved from
  `.config/xonsh/lib/wes_gpu_processes.py`).
- Docker container names resolve via a single `docker ps --no-trunc` matched
  against cgroup scopes; basalt engine children borrow alias/host/port from
  their `serve.server` ancestor.
- Xonsh keeps `aliases["nsfull"] = ["nsfull"]` plus the `ns`/`nss`/`nsfa`
  abbreviations in `rc.d/packages-hardware.xsh`, so the shell commands route
  to the installed console script.
- Colors come from the shared `wes_package` palette.
