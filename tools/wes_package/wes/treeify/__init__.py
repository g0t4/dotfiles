"""Treeify: convert a flat list of paths into a tree view."""

from __future__ import annotations

from .color import ColorScheme
from .icons import FILE_ICON, FILE_ICONS, FOLDER_ICON
from .tree import Node, build_tree, render_tree, render_trees, treeify_paths

__all__ = [
    "ColorScheme",
    "FILE_ICON",
    "FILE_ICONS",
    "FOLDER_ICON",
    "Node",
    "build_tree",
    "render_tree",
    "render_trees",
    "treeify_paths",
]
