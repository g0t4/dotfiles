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

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

__all__ = [
    "FILE_ICON",
    "FILE_ICONS",
    "FOLDER_ICON",
    "Node",
    "build_tree",
    "render_tree",
    "render_trees",
    "treeify_paths",
]


# Nerd Font glyphs used by ``--icons``. These render in Nerd Font terminals
# (e.g. Sauce Code Pro Nerd Font). Adjust to taste.
FOLDER_ICON = ""  # nf-fa-folder
FILE_ICON = ""  # nf-fa-file

FILE_ICONS: dict[str, str] = {
    # languages
    "py": "",  # nf-dev-python
    "js": "",  # nf-dev-javascript
    "mjs": "",
    "cjs": "",
    "ts": "",  # nf-dev-typescript
    "tsx": "",
    "jsx": "",  # nf-dev-react
    "rs": "",  # nf-dev-rust
    "go": "",  # nf-dev-go
    "c": "",  # nf-dev-c
    "h": "",
    "cpp": "",  # nf-dev-cpp
    "cc": "",
    "hpp": "",
    "java": "",  # nf-dev-java
    "lua": "",  # nf-dev-lua
    "rb": "",  # nf-dev-ruby
    "php": "",  # nf-dev-php
    "kt": "",  # nf-dev-kotlin
    "swift": "",  # nf-dev-swift
    # web
    "html": "",  # nf-fa-html5
    "htm": "",
    "css": "",  # nf-dev-css3
    "scss": "",  # nf-dev-sass
    "json": "",  # nf-dev-json
    "md": "",  # nf-md-language_markdown
    "markdown": "",
    "yml": "",  # nf-dev-yaml
    "yaml": "",
    "toml": "",
    # data / docs
    "txt": "",  # nf-fa-file
    "pdf": "",  # nf-fa-file-pdf-o
    "doc": "",  # nf-fa-file-word-o
    "docx": "",
    "xls": "",  # nf-fa-file-excel-o
    "xlsx": "",
    "csv": "",
    "ppt": "",  # nf-fa-file-powerpoint-o
    "pptx": "",
    # media
    "png": "",  # nf-fa-file-image-o
    "jpg": "",
    "jpeg": "",
    "gif": "",
    "svg": "",
    "webp": "",
    "mp3": "",  # nf-fa-file-audio-o
    "wav": "",
    "flac": "",
    "ogg": "",
    "mp4": "",  # nf-fa-file-video-o
    "mkv": "",
    "avi": "",
    "mov": "",
    # archives
    "zip": "",  # nf-fa-file-archive-o
    "tar": "",
    "gz": "",
    "7z": "",
    "rar": "",
    # config / misc
    "sh": "",  # nf-md-language_bash
    "bash": "",
    "zsh": "",
    "fish": "",
    "conf": "",
    "cfg": "",
    "ini": "",
    "env": "",
    "git": "",  # nf-dev-git
    "lock": "",
    "sql": "",  # nf-dev-database
    "db": "",
}

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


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
    unique portion of the tree. Empty strings are ignored.
    """
    roots: list[Node] = []

    for path_str in paths:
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
        for i, component in enumerate(components[1:]):
            # All components except the final one are path prefixes
            # (directories). The final component is a directory only if the
            # path itself ends in a directory (trailing slash).
            is_dir = i < last_index - 1 or ends_in_dir
            child = _add_or_find_child(current, component)
            child.is_dir = child.is_dir or is_dir
            current = child

    return roots


def _extension(name: str) -> str:
    """Return the lowercase file extension of a name, or '' if none."""
    # ``tree`` may receive fd's colored output. Ignore terminal escapes when
    # selecting an icon, while preserving them in the rendered name.
    base = _ANSI_ESCAPE_RE.sub("", name).rsplit("/", 1)[-1]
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
