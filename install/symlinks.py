#!/usr/bin/env python3
"""Check or create the symlinks managed by this checkout.

With dropbox_sync_dir set, also link ~/knowledge when its sibling
Private/Knowledge exists. Its welcome.md supplies the shared agent invitation.
Link ~/.agents/skills when the private skills directory is available.

  python3 install/symlinks.py --check
  python3 install/symlinks.py
"""

import os
import argparse
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import sys


@dataclass(frozen=True)
class DesiredLink:
    destination: Path
    source: Path
    target_is_directory: bool
    previous_source: Path | None = None


def desired_links(repo: Path, home: Path) -> list[DesiredLink]:
    home_dotconfig = home / ".config"
    repo_configs = repo / ".config"
    links = [
        DesiredLink(home_dotconfig / "xonsh", repo_configs / "xonsh", target_is_directory=True),
        DesiredLink(home / ".inputrc", repo_configs / "inputrc/.inputrc", target_is_directory=False),
        DesiredLink(home / ".editrc", repo_configs / "editrc/.editrc", target_is_directory=False),
        DesiredLink(home_dotconfig / "tree-sitter/config.json", repo_configs / "tree-sitter/config.json", target_is_directory=False),
        DesiredLink(home_dotconfig / "bat", repo_configs / "bat", target_is_directory=True),
        DesiredLink(home / ".grc", repo / ".grc", target_is_directory=True),
        DesiredLink(home_dotconfig / "git/attributes", repo_configs / "git/attributes", target_is_directory=False),
        DesiredLink(home_dotconfig / "git/ignore", repo_configs / "git/ignore", target_is_directory=False),
        DesiredLink(home_dotconfig / "git/hooks", repo_configs / "git/hooks", target_is_directory=True),
        DesiredLink(
            home / "bin/git-commit-with-function-context",
            repo / "git/git-commit-with-function-context",
            target_is_directory=False,
        ),
        DesiredLink(
            home / "bin/git-prune-unpushed-reflog",
            repo / "git/git-prune-unpushed-reflog",
            target_is_directory=False,
        ),
        DesiredLink(home / "bin/git-tail", repo / "git/git-tail", target_is_directory=False),
        DesiredLink(home_dotconfig / "lesskey", repo_configs / "lesskey", target_is_directory=False),
        DesiredLink(home_dotconfig / "uv/uv.toml", repo_configs / "uv/uv.toml", target_is_directory=False),
        DesiredLink(home_dotconfig / "fd/ignore", repo_configs / "fd/ignore", target_is_directory=False),
        DesiredLink(home_dotconfig / "dust/config.toml", repo_configs / "dust/config.toml", target_is_directory=False),
        DesiredLink(home / ".bashrc", repo / "bash/.bashrc", target_is_directory=False),
        DesiredLink(home / ".bash_profile", repo / "bash/.bash_profile", target_is_directory=False),
        DesiredLink(home / ".bash_logout", repo / "bash/.bash_logout", target_is_directory=False),
        DesiredLink(home_dotconfig / "ask-openai", repo_configs / "ask-openai", target_is_directory=True),
        DesiredLink(home_dotconfig / "nix/nix.conf", repo / "nix/nix.conf", target_is_directory=False),
    ]
    if sys.platform == "darwin":
        links.extend([
            DesiredLink(home / ".hammerspoon/init.lua", repo_configs / "hammerspoon/init.lua", target_is_directory=False),
            DesiredLink(home / ".hammerspoon/config", repo_configs / "hammerspoon/config", target_is_directory=True),
            DesiredLink(home_dotconfig / "ghostty/config", repo_configs / "ghostty/config", target_is_directory=False),
        ])
        iterm = home / "Library/Application Support/iTerm2"
        if iterm.is_dir():
            links.append(DesiredLink(iterm / "Scripts", repo / "iterm2/scripts", target_is_directory=True))
    elif sys.platform == "linux":
        links.append(DesiredLink(home / ".gitconfig", repo / "git/linux.gitconfig", target_is_directory=False))

    if shutil.which("nvim"):
        nvim = home_dotconfig / "nvim"
        nvim_source = repo_configs / "nvim"
        links.extend([
            DesiredLink(nvim / "init.lua", nvim_source / "init.lua", target_is_directory=False),
            DesiredLink(nvim / "colors/wes.lua", nvim_source / "colors/wes.lua", target_is_directory=False),
            DesiredLink(nvim / "lua", nvim_source / "lua", target_is_directory=True),
            DesiredLink(nvim / "queries", nvim_source / "queries", target_is_directory=True),
            DesiredLink(nvim / "after", nvim_source / "after", target_is_directory=True),
            DesiredLink(nvim / "coc-settings.json", nvim_source / "coc-settings.json", target_is_directory=False),
            DesiredLink(nvim / "snippets", nvim_source / "snippets", target_is_directory=True),
            DesiredLink(nvim / "UltiSnips", nvim_source / "UltiSnips", target_is_directory=True),
        ])
    if shutil.which("zed"):
        links.append(DesiredLink(home_dotconfig / "zed/settings.json", repo_configs / "zed/settings.json", target_is_directory=False))
    if shutil.which("zellij"):
        links.append(DesiredLink(home_dotconfig / "zellij/config.kdl", repo_configs / "zellij/config.kdl", target_is_directory=False))
    if (home_dotconfig / "fish").is_dir():
        links.append(DesiredLink(home_dotconfig / "fish/config.fish", repo / "fish/config/config.fish", target_is_directory=False))
    if (home / ".ipython").is_dir():
        profile = home / ".ipython/profile_default"
        profile_source = repo / ".ipython/profile_default"
        links.extend([
            DesiredLink(profile / "ipython_config.py", profile_source / "ipython_config.py", target_is_directory=False),
            DesiredLink(profile / "ipython_kernel_config.py", profile_source / "ipython_kernel_config.py", target_is_directory=False),
        ])

    knowledge = home / "knowledge"
    if sync_dir := os.environ.get("dropbox_sync_dir"):
        sync_dir = Path(sync_dir).expanduser().absolute()
        links.append(DesiredLink(
            home / ".local" / "sync",
            sync_dir / "dotlocal",
            target_is_directory=True,
        ))

        knowledge = sync_dir.parent / "Private/Knowledge"
        if knowledge.is_dir():
            links.append(DesiredLink(home / "knowledge", knowledge, target_is_directory=True))
            welcome = knowledge / "welcome.md"
            if welcome.is_file():
                links.append(DesiredLink(home / ".agents/AGENTS.md", welcome, target_is_directory=False))
                # Leave personal instructions (e.g. Codex preferences or a Claude import) alone.
                gemini = home / ".gemini/GEMINI.md"
                if (shutil.which("gemini") or gemini.parent.is_dir()) and (gemini.is_symlink() or not gemini.exists()):
                    links.append(DesiredLink(gemini, welcome, target_is_directory=False))

    if (knowledge / "skills").is_dir():
        links.append(DesiredLink(
            home / ".agents/skills", knowledge / "skills", target_is_directory=True,
            previous_source=ask_openai_checkout(repo) / ".agents/global/skills",
        ))

    return links


def ask_openai_checkout(repo: Path) -> Path:
    return repo.parent / "ask-openai.nvim"


def bootstrap_checkout(checkout: Path) -> bool:
    if checkout.exists() or checkout.is_symlink():
        return True
    try:
        subprocess.run(
            ["git", "clone", "--quiet", f"https://github.com/g0t4/{checkout.name}", str(checkout)],
            check=True,
        )
        return True
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Could not clone {checkout}: {error}", file=sys.stderr)
        return False


def reconcile_trace_observer(project: Path, *, check: bool) -> bool:
    if not (project / "pyproject.toml").is_file():
        print(f"Missing trace_observer project: {project} (try --bootstrap for a missing checkout)", file=sys.stderr)
        return False
    try:
        if check:
            bin_dir = subprocess.check_output(["uv", "tool", "dir", "--bin"], text=True).strip()
            subprocess.run([str(Path(bin_dir) / "trace_observer"), "--help"],
                           stdout=subprocess.DEVNULL, check=True)
        else:
            subprocess.run(["uv", "tool", "install", "--editable", str(project)], check=True)
        return True
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Could not {'check' if check else 'install'} trace_observer: {error}", file=sys.stderr)
        return False


def reconcile_hushlogin(path: Path, *, check: bool) -> bool:
    if path.is_file():
        return True
    if path.exists() or path.is_symlink():
        print(f"Destination already exists: {path} (expected a file)", file=sys.stderr)
        return False
    if check:
        print(f"Missing file: {path}", file=sys.stderr)
        return False
    try:
        path.touch(exist_ok=False)
        print(f"Created file: {path}")
        return True
    except OSError as error:
        print(f"Could not create {path}: {error}", file=sys.stderr)
        return False


def reconcile_link(link: DesiredLink, *, check: bool) -> bool:
    destination, source = link.destination, link.source
    try:
        source_exists = source.is_dir() if link.target_is_directory else source.is_file()
        if not source_exists:
            expected = "directory" if link.target_is_directory else "file"
            print(f"Missing source {expected}: {source}", file=sys.stderr)
            return False

        if destination.is_symlink():
            target = destination.readlink()
            # Migrate only the former installer-owned link, even after its source was removed.
            if link.previous_source is not None and destination.parent / target == link.previous_source:
                if check:
                    print(f"Outdated symlink: {destination} -> {target} (expected {source})", file=sys.stderr)
                    return False
                from tempfile import TemporaryDirectory
                with TemporaryDirectory(dir=destination.parent) as tmp:
                    replacement = Path(tmp) / "link"
                    replacement.symlink_to(source, target_is_directory=link.target_is_directory)
                    replacement.replace(destination)
                print(f"Updated symlink: {destination} -> {source}")
                return True
            try:
                resolved = destination.resolve(strict=True)
            except FileNotFoundError:
                print(f"Broken symlink: {destination} -> {target} (expected {source})", file=sys.stderr)
                return False
            if resolved == source.resolve():
                return True
            print(
                f"Conflicting symlink: {destination} -> {target} (expected {source})",
                file=sys.stderr,
            )
            return False
        if destination.exists():
            print(f"Destination already exists: {destination} (expected a symlink to {source})", file=sys.stderr)
            return False
        if check:
            print(f"Missing symlink: {destination} -> {source}", file=sys.stderr)
            return False

        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.symlink_to(source, target_is_directory=link.target_is_directory)
        print(f"Created symlink: {destination} -> {source}")
        return True
    except (OSError, RuntimeError) as error:
        print(f"Could not check or create {destination}: {error}", file=sys.stderr)
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="report differences without creating links")
    mode.add_argument("--bootstrap", action="store_true", help="clone missing ask-openai.nvim and datasets checkouts")
    parser.add_argument("--skip-trace-observer", action="store_true",
                        help="leave trace_observer to the caller (used by the dotfiles updater)")
    args = parser.parse_args()
    repo, home = Path(__file__).resolve().parents[1], Path.home()
    results = [bootstrap_checkout(ask_openai_checkout(repo))] if args.bootstrap else []
    if not args.skip_trace_observer:
        datasets = repo.parent / "datasets"
        if args.bootstrap:
            results.append(bootstrap_checkout(datasets))
        results.append(reconcile_trace_observer(datasets / "ask_traces", check=args.check))
    results.extend(reconcile_link(link, check=args.check) for link in desired_links(repo, home))
    results.append(reconcile_hushlogin(home / ".hushlogin", check=args.check))
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
