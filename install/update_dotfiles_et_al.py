#!/usr/bin/env python3
"""Check or update the core checkouts and their uv environments."""

import argparse
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import sys


DOTFILES = Path(__file__).resolve().parents[1]
LLAMA_SERVER = DOTFILES.parent / "langchain-llama-server"
ASK_OPENAI = DOTFILES.parent / "ask-openai.nvim"
DEVTOOLS = DOTFILES.parent / "devtools.nvim"
DOTFILES_TOOLS = DOTFILES / "tools"
WES_PACKAGE = DOTFILES_TOOLS / "wes_package"
MCP_ADAPTERS = DOTFILES.parents[1] / "langchain-ai" / "langchain-mcp-adapters"
DATASETS = DOTFILES.parent / "datasets"
REPOS = (DOTFILES, LLAMA_SERVER, ASK_OPENAI, DEVTOOLS, DATASETS)


def report_xonsh(run):
    login_shell = pwd.getpwuid(os.getuid()).pw_shell
    print(f"Configured login shell: {login_shell}", flush=True)
    print(f"xonsh on PATH: {shutil.which('xonsh') or 'missing'}", flush=True)
    bin_dir = run("uv launcher directory", ["uv", "tool", "dir", "--bin"], capture=True)
    if not bin_dir:
        return
    launcher = Path(bin_dir) / "xonsh"
    print(f"uv Xonsh launcher: {launcher} -> {launcher.resolve()}", flush=True)
    if Path(login_shell) != launcher:
        print("Notice: the configured login shell differs from the uv launcher.", flush=True)
    on_path = shutil.which("xonsh")
    if on_path and Path(on_path).resolve() != launcher.resolve():
        print("Notice: another Xonsh shadows the uv launcher on PATH.", flush=True)
    run("uv Xonsh interpreter", [str(launcher), "--no-rc", "-c", "import sys; print(sys.executable)"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=("check", "update"), nargs="?", default="update",
        help="check local status without fetching, or pull and refresh (default)",
    )
    args = parser.parse_args()
    failures = []

    def run(label, command, *, cwd=None, capture=False):
        print(f"\n== {label} ==", flush=True)
        try:
            result = subprocess.run(
                command, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE if capture else None
            )
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"Failed: {error}", flush=True)
            failures.append(label)
            return None
        return result.stdout.strip() if capture else True

    adapters_present = (MCP_ADAPTERS / "pyproject.toml").is_file()
    if not adapters_present:
        print(f"Missing ask-openai.nvim dependency: {MCP_ADAPTERS}", flush=True)
        failures.append("langchain-mcp-adapters checkout")

    pulled = set()
    for repo in REPOS:
        if not run(f"{repo.name} status", ["git", "status", "--short", "--branch"], cwd=repo):
            continue
        if args.mode == "update" and run(f"{repo.name} pull", ["git", "pull", "--ff-only"], cwd=repo):
            pulled.add(repo)

    symlinks = (sys.executable, str(DOTFILES / "install" / "symlinks.py"))
    if args.mode == "check":
        run("Dotfiles symlinks", (*symlinks, "--check"))
    elif DOTFILES in pulled:
        run("Dotfiles symlinks", (*symlinks, "--skip-trace-observer"))
    else:
        print("Skipped dotfiles symlinks: dotfiles pull failed.", flush=True)

    if args.mode == "update":
        sync_locked = ("uv", "sync", "--locked")
        # Preserve opt-in packages such as Slop Reel's macOS build dependencies.
        sync_tools = (*sync_locked, "--inexact")
        install_editable = ("uv", "tool", "install", "--force", "--editable", ".")
        shared_sources = {DOTFILES, LLAMA_SERVER}
        ask_sources = shared_sources | {ASK_OPENAI}
        steps = (
            ("langchain-llama-server sync", LLAMA_SERVER, sync_locked, {LLAMA_SERVER}),
            ("clanker_mode sync", DOTFILES_TOOLS / "clanker_mode", sync_tools, shared_sources),
            ("pip-rot sync", DOTFILES_TOOLS / "pip-rot", sync_tools, {DOTFILES}),
            ("slop_reel sync", DOTFILES_TOOLS / "slop_reel", sync_tools, shared_sources),
            ("wes_package sync", WES_PACKAGE, sync_tools, {DOTFILES}),
            # clankerd, voiced, and the other Python tools share the repo's .venv.
            ("ask-openai.nvim sync", ASK_OPENAI, sync_tools, ask_sources),
            ("trace_observer tool", DATASETS / "ask_traces", install_editable, {DATASETS}),
            ("dotfiles tool", DOTFILES, install_editable, shared_sources),
            ("wes_package tool", WES_PACKAGE, install_editable, shared_sources),
            ("ask-openai.nvim tool", ASK_OPENAI, install_editable, ask_sources),
            (
                "Xonsh tool", DOTFILES,
                ("uv", "tool", "install", "--force", "xonsh[full]",
                 "--with-requirements", str(DOTFILES / "xonsh" / "requirements.txt"),
                 "--with-editable", str(LLAMA_SERVER), "--with-editable", str(WES_PACKAGE),
                 "--python", "3.12"),
                shared_sources,
            ),
        )
        for label, directory, command, sources in steps:
            missing = sorted(repo.name for repo in sources - pulled)
            if directory == ASK_OPENAI and not adapters_present:
                missing.append("langchain-mcp-adapters")
            if missing:
                print(f"Skipped {label}: {', '.join(missing)} unavailable or pull failed.", flush=True)
                failures.append(label)
                continue
            # Without this check, uv can discover a parent project instead.
            if command[:2] == ("uv", "sync") and not (directory / "pyproject.toml").is_file():
                print(f"Skipped {label}: missing {directory / 'pyproject.toml'}.", flush=True)
                failures.append(label)
                continue
            if label == "Xonsh tool" and not run(
                "Xonsh package check", ["bash", str(DOTFILES / "xonsh" / "install_xonsh.sh"), "--check"]
            ):
                continue
            run(label, command, cwd=directory)

    run("Installed uv tools", ["uv", "tool", "list"])
    report_xonsh(run)
    if failures:
        print(f"\nNeeds attention: {', '.join(failures)}", flush=True)
        return 1
    print(f"\n{args.mode.capitalize()} complete.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
