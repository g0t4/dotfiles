"""Turn a flat list of paths into a tree.

This module powers both the ``treeify`` CLI (generic path-to-tree converter)
and the ``tree`` CLI (combines ``fd`` + ``treeify``). It is also usable as a
library from any Python code.

The path-component splitting mirrors Rust's ``Path::components()`` so the
behavior matches the original cargo ``treeify`` tool:

- ``./a.txt`` → root ``.``, child ``a.txt``
- ``/tmp/foo`` → root ``/``, children ``tmp``, ``foo``
- ``subdir/c.txt`` → root ``subdir``, child ``c.txt``
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

__all__ = ["Node", "build_tree", "render_tree", "render_trees"]


@dataclass
class Node:
    """A single node in a tree."""

    name: str
    children: list["Node"] = field(default_factory=list)


def _path_components(path_str: str) -> list[str]:
    """Split a path into components, matching Rust's Path::components() semantics.

    Keeps the leading ``.`` for ``./`` prefixed relative paths and the leading
    ``/`` for absolute paths so the root label matches the cargo treeify tool.
    """
    path_str = path_str.strip()
    if not path_str:
        return []

    if path_str == ".":
        return ["."]

    if path_str.startswith("./"):
        return ["."] + list(Path(path_str[2:]).parts)

    path = Path(path_str)
    if path.is_absolute():
        parts = list(path.parts)
        if parts and parts[0] == "/":
            return ["/"] + parts[1:]
        return parts

    return list(path.parts)


def _find_node(roots: list[Node], name: str) -> Node | None:
    """Find a root node by name."""
    for root in roots:
        if root.name == name:
            return root
    return None


def _add_or_find_child(parent: Node, name: str) -> Node:
    """Add a child node, merging with an existing node of the same name."""
    for child in parent.children:
        if child.name == name:
            return child
    child = Node(name=name)
    parent.children.append(child)
    return child


def build_tree(paths: Iterable[str]) -> list[Node]:
    """Build a list of root nodes from a flat list of path strings.

    Duplicate path components are merged so each path contributes its
    unique portion of the tree. Empty lines are ignored.
    """
    roots: list[Node] = []

    for path_str in paths:
        components = _path_components(path_str)
        if not components:
            continue

        # Find or create the root node
        root_name = components[0]
        root = _find_node(roots, root_name)
        if root is None:
            root = Node(name=root_name)
            roots.append(root)

        # Insert remaining components, merging duplicates
        current = root
        for component in components[1:]:
            current = _add_or_find_child(current, component)

    return roots


def _render_line(name: str, lasts: list[bool], ascii_mode: bool) -> str:
    """Render a single tree line with branch characters."""
    if ascii_mode:
        vertical = "|"
        branch = "|-- "
        last_branch = "\\-- "
    else:
        vertical = "│"
        branch = "├── "
        last_branch = "└── "

    if not lasts:
        return name

    prefix = ""
    for last in lasts[:-1]:
        prefix += "    " if last else f"{vertical}   "
    prefix += last_branch if lasts[-1] else branch
    return prefix + name


def _render_tree_lines(root: Node, ascii_mode: bool, lasts: list[bool]) -> list[str]:
    """Render a tree node and all of its descendants."""
    lines = [_render_line(root.name, lasts, ascii_mode)]

    lasts.append(False)
    for i, child in enumerate(root.children):
        if i + 1 == len(root.children):
            lasts[-1] = True
        lines.extend(_render_tree_lines(child, ascii_mode, lasts))
    lasts.pop()

    return lines


def render_tree(root: Node, ascii_mode: bool = False) -> str:
    """Render a single tree node to a string."""
    return "\n".join(_render_tree_lines(root, ascii_mode, []))


def render_trees(roots: Iterable[Node], ascii_mode: bool = False) -> str:
    """Render multiple trees to a string, separated by newlines."""
    lines: list[str] = []
    for root in roots:
        lines.extend(_render_tree_lines(root, ascii_mode, []))
    return "\n".join(lines)


def treeify_paths(paths: Iterable[str], ascii_mode: bool = False) -> str:
    """Convenience: build trees from paths and render them."""
    roots = build_tree(paths)
    return render_trees(roots, ascii_mode=ascii_mode)
