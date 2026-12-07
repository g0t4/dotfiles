"""Turn a flat list of paths into a tree.

The path-component splitting mirrors Rust's ``Path::components()`` so the
behavior matches the original cargo ``treeify`` tool:

- ``./a.txt`` → root ``.``, child ``a.txt``
- ``/tmp/foo`` → root ``/``, children ``tmp``, ``foo``
- ``subdir/c.txt`` → root ``subdir``, child ``c.txt``

Paths may carry ANSI color escape sequences (``fd --color always``).
Structure and merging use only the visible characters — so the same
directory arriving in different color forms (its own entry line versus a
file's path prefix) still merges into one node — while the colors are
preserved in the rendered names.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

from .icons import FILE_ICON, FILE_ICONS, FOLDER_ICON

__all__ = [
    "Node",
    "build_tree",
    "render_tree",
    "render_trees",
    "treeify_paths",
]


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_TRAILING_ANSI_RE = re.compile(r"(?:\x1b\[[0-?]*[ -/]*[@-~])+$")
_RESET_AT_END_RE = re.compile(r"\x1b\[(?:0+)?m$")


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
    """Find a root node by its visible (ANSI-stripped) name."""
    for root in roots:
        if _strip_ansi(root.name) == name:
            return root
    return None


def _find_child(parent: Node, name: str) -> Node | None:
    """Find a child node by its visible (ANSI-stripped) name."""
    for child in parent.children:
        if _strip_ansi(child.name) == name:
            return child
    return None


def _balanced_display_name(piece: str) -> str:
    """Normalize a raw path piece for use as a tree node's display name.

    fd can leave a color style open at the end of a piece: a directory entry
    colors the trailing '/' separately, leaving a dangling color code on the
    name piece, while a file's directory prefix may open a color without
    ever closing it. A style left active at the end of a name would bleed
    into the branch characters of following lines, so drop escape sequences
    that trail the last visible character and append a reset if the piece
    would still end with an active style.
    """
    if not _ANSI_ESCAPE_RE.search(piece):
        return piece  # no color codes; nothing to balance
    balanced = _TRAILING_ANSI_RE.sub("", piece)
    if not _strip_ansi(balanced):
        return balanced  # escapes only, no visible name
    if not _RESET_AT_END_RE.search(balanced):
        balanced += "\x1b[0m"
    return balanced


def _display_names(raw_path: str, components: list[str]) -> list[str]:
    """Pair visible path components with their raw, colored pieces.

    Structure comes from the ANSI-stripped ``components``; the raw pieces of
    ``raw_path`` supply display names so colors survive into the rendered
    tree. Raw pieces without visible characters are coloring artifacts (the
    empty piece before an absolute path's leading '/', a lone reset after a
    colored trailing slash) and are skipped.
    """
    pieces = raw_path.split("/")
    displays: list[str] = []
    index = 0
    for component in components:
        if component == "/":
            # Absolute path: the piece before the first '/' is a coloring
            # artifact standing in for the '/' root; consume it.
            if pieces and not _strip_ansi(pieces[0]):
                index = 1
            displays.append(component)
        else:
            while index < len(pieces) and not _strip_ansi(pieces[index]):
                index += 1
            if index < len(pieces):
                displays.append(_balanced_display_name(pieces[index]))
                index += 1
            else:
                displays.append(component)
    return displays


def build_tree(paths: Iterable[str]) -> list[Node]:
    """Build a list of root nodes from a flat list of path strings.

    Duplicate path components are merged so each path contributes its
    unique portion of the tree. Empty strings are ignored.

    Paths may carry ANSI color codes (``fd --color always``). Components are
    merged by their visible characters, so the same directory arriving in
    different color forms — its own entry line versus a file's path prefix —
    still merges into a single node; the raw pieces are kept for display.
    """
    roots: list[Node] = []

    for raw_path in paths:
        if not raw_path:
            continue
        # Structure is driven by the visible characters; the raw pieces keep
        # their color codes for display.
        clean_path = _strip_ansi(raw_path)
        if not clean_path:
            continue
        # fd emits directories with a trailing '/', which tells us the last
        # component is a directory (even when it has no children listed).
        # The '/' may be followed by color resets, so check the stripped path.
        ends_in_dir = clean_path.endswith("/") or clean_path.endswith("\\")
        components = _path_components(clean_path)
        if not components:
            continue
        displays = _display_names(raw_path, components)

        # Find or create the root node
        root_name = components[0]
        root = _find_node(roots, root_name)
        if root is None:
            root = Node(name=displays[0])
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
                child = Node(name=displays[offset + 1])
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


def _render_line(name: str, lasts: list[bool], ascii_mode: bool, icon: str | None = None) -> str:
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
    if not lasts:
        return display_name

    prefix = ""
    for last in lasts[:-1]:
        prefix += "    " if last else f"{vertical}   "
    prefix += last_branch if lasts[-1] else branch
    return prefix + display_name


def _render_tree_lines(
    root: Node, ascii_mode: bool, lasts: list[bool], icons: bool = False
) -> list[str]:
    """Render a tree node and all of its descendants."""
    icon = _node_icon(root) if icons else None
    lines = [_render_line(root.name, lasts, ascii_mode, icon)]

    lasts.append(False)
    for i, child in enumerate(root.children):
        if i + 1 == len(root.children):
            lasts[-1] = True
        lines.extend(_render_tree_lines(child, ascii_mode, lasts, icons))
    lasts.pop()

    return lines


def render_tree(root: Node, ascii_mode: bool = False, icons: bool = False) -> str:
    """Render a single tree node to a string."""
    return "\n".join(_render_tree_lines(root, ascii_mode, [], icons))


def render_trees(roots: Iterable[Node], ascii_mode: bool = False, icons: bool = False) -> str:
    """Render multiple trees to a string, separated by newlines."""
    lines: list[str] = []
    for root in roots:
        lines.extend(_render_tree_lines(root, ascii_mode, [], icons))
    return "\n".join(lines)


def treeify_paths(paths: Iterable[str], ascii_mode: bool = False, icons: bool = False) -> str:
    """Convenience: build trees from paths and render them."""
    roots = build_tree(paths)
    return render_trees(roots, ascii_mode=ascii_mode, icons=icons)
