"""Combine ``fd`` + ``treeify`` to render a directory as a tree.

This module provides the library core for the ``tree`` command, and is also
usable from Python code. It runs ``fd`` to list files (respecting ignore
files) and builds a tree using ``wes.treeify``.

It supports passing through additional ``fd`` options, and handles ANSI
color codes emitted by ``fd --color always`` by stripping them before
treeifying.
"""

from __future__ import annotations

import re
import os
import subprocess

from wes.treeify import Node, render_tree

__all__ = [
    "build_directory_tree",
    "render_directory",
]


# Matches ANSI escape sequences like ``\x1b[1;34m``
ANSI_ESCAPE_PATTERN = re.compile(r"\x1b\[[0-9;]*m")


# TODOs
# can we get icons like `eza`
#
# *** pass `fd` args (at least the ones I prefer to use)
#   --type dir    # limit to dirs
#   --unrestricted
#   --hidden
#   --color auto/always/none  # we may need to decide for the fd command and just tell it which value to use?
#
#   these should be tab completable... perhaps we can use `fd` for tab completion after our additions (if we have any)

def _normalize_path(path: str = ".") -> str:
    """Normalize a path string for use as a fd search path and root label.

    Expands ``~`` and removes trailing slashes (except for root ``/``).
    Symlinks are not resolved so the root label matches what the user typed.
    """
    path = os.path.expanduser(path)
    while len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    if path == "./":
        path = "."
    return path


def _fd_paths(
    search_path: str,
    *,
    pattern: str = ".",
    hidden: bool = False,
    max_depth: int | None = None,
    extra_args: list[str] | None = None,
    null_separated: bool = False,
) -> list[str]:
    """Run ``fd`` and return the raw output lines, stripped of ANSI codes."""
    args = ["fd", pattern]
    if hidden:
        args.append("-H")
    if max_depth is not None:
        args.extend(["--max-depth", str(max_depth)])
    if null_separated:
        args.append("--print0")
    if extra_args:
        args.extend(extra_args)
    args.append(search_path)

    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"fd failed with exit code {result.returncode}: {result.stderr.strip()}"
        )
    # Strip ANSI color codes emitted by fd --color always
    clean_output = ANSI_ESCAPE_PATTERN.sub("", result.stdout)
    if null_separated:
        return [part for part in clean_output.split("\0") if part]
    return clean_output.splitlines()


def _strip_prefix(line: str, search_path: str) -> str:
    """Strip the search path prefix from an fd output line."""
    if line == search_path:
        return ""

    if search_path == ".":
        prefix = "./"
        if line.startswith(prefix):
            return line[len(prefix):]
        return line

    prefix = search_path + "/"
    if line.startswith(prefix):
        return line[len(prefix):]
    return line


def _add_or_find_child(parent: Node, name: str) -> Node:
    """Add a child node, merging with an existing node of the same name."""
    for child in parent.children:
        if child.name == name:
            return child
    child = Node(name=name)
    parent.children.append(child)
    return child


def build_directory_tree(
    path: str = ".",
    *,
    pattern: str = ".",
    hidden: bool = False,
    max_depth: int | None = None,
    extra_args: list[str] | None = None,
    null_separated: bool = False,
) -> Node:
    """Build a tree for a directory by running ``fd``.

    The root node's label is the normalized search path. Children are built
    from ``fd``'s relative output.
    """
    search_path = _normalize_path(path)
    lines = _fd_paths(
        search_path,
        pattern=pattern,
        hidden=hidden,
        max_depth=max_depth,
        extra_args=extra_args,
        null_separated=null_separated,
    )

    root = Node(name=search_path)
    for line in lines:
        rel_path = _strip_prefix(line, search_path)
        if not rel_path:
            continue
        components = [component for component in rel_path.split("/") if component]
        if not components:
            continue
        current = root
        for component in components:
            current = _add_or_find_child(current, component)

    return root


def render_directory(
    path: str = ".",
    *,
    pattern: str = ".",
    hidden: bool = False,
    max_depth: int | None = None,
    ascii_mode: bool = False,
    extra_args: list[str] | None = None,
    null_separated: bool = False,
) -> str:
    """Render a directory as a tree string."""
    root = build_directory_tree(
        path,
        pattern=pattern,
        hidden=hidden,
        max_depth=max_depth,
        extra_args=extra_args,
        null_separated=null_separated,
    )
    return render_tree(root, ascii_mode=ascii_mode)
