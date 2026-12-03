"""Searchable terminal and pipeline views of the Xonsh abbreviation registry."""

from __future__ import annotations

from dataclasses import dataclass
import inspect
import sys
import re
from typing import TextIO

from rich.console import Console
from rich.table import Table
from rich.syntax import Syntax

from wes_syntax_theme import syntax_theme

from wes_abbreviations import (
    Abbreviation,
    abbreviation_replacement_texts,
    _fish_function_name,
)
import wes_abbreviations


@dataclass(frozen=True)
class AbbreviationListing:
    trigger: str
    expansion: str
    scope: str
    search_text: str
    is_regex: bool = False
    language: str | None = None


def _trigger_text(abbreviation: Abbreviation) -> str:
    if isinstance(abbreviation.trigger, str):
        return abbreviation.trigger
    return f"/{abbreviation.trigger.pattern}/"


def _callback_source(abbreviation: Abbreviation) -> str:
    if not callable(abbreviation.replacement):
        return ""
    try:
        return inspect.getsource(abbreviation.replacement)
    except (OSError, TypeError):
        return ""


def abbreviation_listings(show_fish_functions = False) -> list[AbbreviationListing]:
    registry = wes_abbreviations.XONSH_ABBREVIATIONS
    visible = []
    for abbreviation in registry.abbreviations:
        if abbreviation.internal:
            continue
        trigger = _trigger_text(abbreviation)
        # skip ?? abbrs which are merely a hack to add xonsh like ?? to abbrs
        if trigger.endswith("??"):
            continue
        visible.append(abbreviation)

    expansions = abbreviation_replacement_texts(
        visible, show_fish_functions=show_fish_functions
    )

    listings = []
    for abbreviation, expansion in zip(visible, expansions):
        trigger = _trigger_text(abbreviation)
        scope = " ".join(abbreviation.commands) or abbreviation.position
        search_text = "\n".join(
            (trigger, expansion, scope, _callback_source(abbreviation))
        ).casefold()
        language = "fish" if show_fish_functions and _fish_function_name(abbreviation.replacement) else None
        listings.append(AbbreviationListing(trigger, expansion, scope, search_text, abbreviation.is_regex, language))
    return listings


def search_abbreviations(
    query="", *, prefix=False, regex=False, show_fish_functions=False,
) -> list[AbbreviationListing]:
    listings = abbreviation_listings(show_fish_functions=show_fish_functions)
    if regex:
        # Keep the query unfolded so regex metacharacters (e.g. \W) survive.
        listings = [item for item in listings if item.is_regex]
    else:
        query = query.casefold()
    if not query:
        return listings
    if prefix:
        return [item for item in listings if item.trigger.casefold().startswith(query)]
    return [item for item in listings if re.search(query, item.search_text, re.IGNORECASE)]


def abbreviation_list_alias(
    args, console: Console, **_
):
    values = list(args)
    plain = False
    mode = "any"
    show_fish_functions = False
    regex = False
    query_parts = []
    for value in values:
        if value == "--plain":
            plain = True
        elif value == "--fish-functions":
            show_fish_functions = True
        elif value == "--regex":
            regex = True
        elif value == "--any":
            mode = "any"
        elif value == "--prefix":
            mode = "prefix"
        elif value in ("-h", "--help"):
            console.print(
                "usage: _abbr_list [--any | --prefix] [--regex] [--plain] [--fish-functions] [QUERY]",
            )
            return
        elif value.startswith("-"):
            raise ValueError(f"unknown _abbr_list option: {value}")
        else:
            query_parts.append(value)

    query = " ".join(query_parts)
    listings = search_abbreviations(query, prefix=mode == "prefix", regex=regex, show_fish_functions=show_fish_functions)

    def render_abbreviation_list():
        table = Table(
            show_header=True,
            header_style="bold",
            box=None,
            collapse_padding=True,
            padding=(0, 1),
        )
        table.add_column("Trigger", style="cyan", header_style="cyan", no_wrap=True)
        table.add_column("Expansion", style="white", header_style="white")
        table.add_column("Scope", style="dim", header_style="dim")
        for item in sorted(listings, key=lambda item: item.trigger):
            expansion = (
                Syntax(item.expansion, item.language, theme=syntax_theme(), background_color="default")
                if item.language else item.expansion
            )
            table.add_row(item.trigger, expansion, item.scope)
        console.print(table)

    render_abbreviation_list()
