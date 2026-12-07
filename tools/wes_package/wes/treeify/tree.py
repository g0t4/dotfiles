"""Turn a flat list of paths into a tree.

The path-component splitting mirrors Rust's ``Path::components()`` so the
behavior matches the original cargo ``treeify`` tool:

- ``./a.txt`` → root ``.``, child ``a.txt``
- ``/tmp/foo`` → root ``/``, children ``tmp``, ``foo``
- ``subdir/c.txt`` → root ``subdir``, child ``c.txt``

Paths may carry ANSI color escape sequences (``fd --color always``); they
are stripped. Coloring is opt-in via a ColorScheme built from the
wes.syntax palette's ``fs_*`` roles, so treeify owns the output's colors
instead of preserving whatever the input carried.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

from .color import RESET, ColorScheme, fs_entry_role
from .icons import FILE_ICON, FILE_ICONS, FOLDER_ICON

__all__ = [
    "Node",
    "build_tree",
    "render_tree",
    "render_trees",
    "treeify_paths",
]


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences, keeping only visible characters."""
    return _ANSI_ESCAPE_RE.sub("", text)


@dataclass
class Node:
    """A single node in a tree."""

    name: str
    children: list["Node"] = field(default_factory=list)
    is_dir: bool = False


def _path_components(path_str: str) -> list[str]:
    """Split a path into components, matching Rust's Path::components() semantics.

    Keeps the leading ``.`` for ``./`` prefixed relative paths and the leading
    ``/`` for absolute paths so the root label matches the cargo treeify tool.
    """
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


def _find_child(parent: Node, name: str) -> Node | None:
    """Find a child node by name."""
    for child in parent.children:
        if child.name == name:
            return child
    return None


def build_tree(paths: Iterable[str]) -> list[Node]:
    """Build a list of root nodes from a flat list of path strings.

    Duplicate path components are merged so each path contributes its
    unique portion of the tree. Empty strings are ignored.
    ANSI color codes in the input are stripped: treeify owns coloring via a
    ColorScheme instead of preserving input codes.
    """
    roots: list[Node] = []

    for raw_path in paths:
        if not raw_path:
            continue
        path_str = _strip_ansi(raw_path)
        if not path_str:
            continue
        # fd emits directories with a trailing '/', which tells us the last
        # component is a directory (even when it has no children listed).
        ends_in_dir = path_str.endswith("/") or path_str.endswith("\\")
        components = _path_components(path_str)
        if not components:
            continue

        # Find or create the root node
        root_name = components[0]
        root = _find_node(roots, root_name)
        if root is None:
            root = Node(name=root_name)
            roots.append(root)
        # A root is a directory if it's a path prefix (more components
        # follow), the listed path is itself a directory (trailing slash),
        # or it's the current/root dir ('.' or '/').
        root_is_dir = len(components) > 1 or ends_in_dir or root_name in (".", "/")
        root.is_dir = root.is_dir or root_is_dir

        # Insert remaining components, merging duplicates
        current = root
        last_index = len(components) - 1
        for offset, component in enumerate(components[1:]):
            # All components except the final one are path prefixes
            # (directories). The final component is a directory only if the
            # path itself ends in a directory (trailing slash).
            is_dir = offset < last_index - 1 or ends_in_dir
            child = _find_child(current, component)
            if child is None:
                child = Node(name=component)
                current.children.append(child)
            child.is_dir = child.is_dir or is_dir
            current = child

    return roots


def _extension(name: str) -> str:
    """Return the lowercase file extension of a name, or '' if none."""
    # ``tree`` may receive fd's colored output. Ignore terminal escapes when
    # selecting an icon, while preserving them in the rendered name.
    base = _strip_ansi(name).rsplit("/", 1)[-1]
    if "." in base and not base.startswith("."):
        return base.rsplit(".", 1)[1].lower()
    return ""


def _icon_for_filename(name: str) -> str:
    """Return the Nerd Font icon for a file name."""
    return FILE_ICONS.get(_extension(name), FILE_ICON)


def _node_icon(node: Node) -> str:
    """Return the icon to prepend to a rendered node."""
    if node.is_dir or node.children:
        return FOLDER_ICON
    return _icon_for_filename(node.name)


def _join_path(parent: str, name: str) -> str:
    """Join a child path component onto its parent path."""
    if parent == "/":
        return "/" + name
    return f"{parent}/{name}"


def _render_line(
    name: str,
    lasts: list[bool],
    ascii_mode: bool,
    icon: str | None = None,
    scheme: ColorScheme | None = None,
    role: str | None = None,
) -> str:
    """Render a single tree line with branch characters."""
    if ascii_mode:
        vertical = "|"
        branch = "|-- "
        last_branch = "\\-- "
    else:
        vertical = "│"
        branch = "├── "
        last_branch = "└── "

    display_name = f"{icon} {name}" if icon else name
    if scheme is not None and role is not None:
        sgr = scheme.sgr(role)
        if sgr is not None:
            display_name = f"{sgr}{display_name}{RESET}"
    if not lasts:
        return display_name

    prefix = ""
    for last in lasts[:-1]:
        prefix += "    " if last else f"{vertical}   "
    prefix += last_branch if lasts[-1] else branch
    return prefix + display_name


def _render_tree_lines(
    root: Node,
    ascii_mode: bool,
    lasts: list[bool],
    icons: bool = False,
    scheme: ColorScheme | None = None,
    path: str | None = None,
) -> list[str]:
    """Render a tree node and all of its descendants.

    ``path`` is the node's filesystem path (relative to this process's cwd),
    used to lstat entry types when a scheme is active.
    """
    if path is None:
        path = root.name
    role = (
        fs_entry_role(root.name, path, has_children=bool(root.children))
        if scheme is not None
        else None
    )
    icon = _node_icon(root) if icons else None
    lines = [_render_line(root.name, lasts, ascii_mode, icon, scheme, role)]

    lasts.append(False)
    for i, child in enumerate(root.children):
        if i + 1 == len(root.children):
            lasts[-1] = True
        lines.extend(
            _render_tree_lines(
                child, ascii_mode, lasts, icons, scheme, _join_path(path, child.name)
            )
        )
    lasts.pop()

    return lines


def render_tree(
    root: Node,
    ascii_mode: bool = False,
    icons: bool = False,
    scheme: ColorScheme | None = None,
) -> str:
    """Render a single tree node to a string."""
    return "\n".join(_render_tree_lines(root, ascii_mode, [], icons, scheme))


def render_trees(
    roots: Iterable[Node],
    ascii_mode: bool = False,
    icons: bool = False,
    scheme: ColorScheme | None = None,
) -> str:
    """Render multiple trees to a string, separated by newlines."""
    lines: list[str] = []
    for root in roots:
        lines.extend(_render_tree_lines(root, ascii_mode, [], icons, scheme))
    return "\n".join(lines)


def treeify_paths(
    paths: Iterable[str],
    ascii_mode: bool = False,
    icons: bool = False,
    scheme: ColorScheme | None = None,
) -> str:
    """Convenience: build trees from paths and render them."""
    roots = build_tree(paths)
    return render_trees(roots, ascii_mode=ascii_mode, icons=icons, scheme=scheme)
