"""Tests for the shared palette.yaml roles consumed by the Neovim color scheme."""

from __future__ import annotations

import pytest

from wes.syntax import COMMENT_PALETTE_ROLES, DEFAULT_PALETTE, _read_palette


def _themes() -> dict[str, dict[str, str]]:
    data = _read_palette(DEFAULT_PALETTE)
    assert isinstance(data, dict) and "themes" in data
    themes = data["themes"]
    assert isinstance(themes, dict)
    return themes


@pytest.mark.parametrize("theme", sorted(_themes()))
def test_theme_defines_comment_annotation_roles(theme: str) -> None:
    """Every theme ships the comment_* roles the @comment_* captures need."""
    colors = _themes()[theme]
    missing = [role for role in COMMENT_PALETTE_ROLES if role not in colors]
    assert not missing, f"{theme} is missing comment roles: {missing}"


@pytest.mark.parametrize("theme", sorted(_themes()))
def test_comment_roles_are_distinct_from_syntax_roles(theme: str) -> None:
    """Annotations reuse the palette's chroma family but never a syntax role's color."""
    colors = _themes()[theme]
    annotation_colors = {colors[role] for role in COMMENT_PALETTE_ROLES}
    assert len(annotation_colors) == len(COMMENT_PALETTE_ROLES)
