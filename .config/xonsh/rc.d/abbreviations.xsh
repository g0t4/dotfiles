"""Visible command abbreviations backed by Xonsh's completion parser."""

from xonsh.built_ins import XSH
from xonsh.events import events

aliases = XSH.aliases

import subprocess

from rich.console import Console

from prompt_toolkit.application import run_in_terminal
from prompt_toolkit.filters import Condition, EmacsInsertMode, IsSearching, ViInsertMode
from prompt_toolkit.input import ansi_escape_sequences
from prompt_toolkit.input.vt100_parser import _IS_PREFIX_OF_LONGER_MATCH_CACHE
from prompt_toolkit.keys import Keys
from xonsh.completers.completer import add_one_completer
from xonsh.completers.tools import (
    RichCompletion,
    contextual_command_completer,
    non_exclusive_completer,
)
from xonsh.shells.ptk_shell.key_bindings import (
    carriage_return,
    should_confirm_completion,
)

import wes_abbreviations
from wes_abbreviation_help import (
    abbreviation_help_alias,
    register_abbreviation_help,
)
from wes_abbreviation_list import abbreviation_list_alias
from wes_xonsh_abbreviations import (
    AbbreviationExpansionError,
    XonshAbbreviationExpander,
    abbreviation_completion_candidates,
    abbreviation_picker_rows,
    apply_abbreviation_selection,
    context_from_completion,
    expand_abbreviation_on_space,
    install_abbreviation_completion_order,
)

from wes_logging import ensure_logger_is_setup, get_wes_logger, get_console
ensure_logger_is_setup()
log = get_wes_logger("abbrs")

register_abbreviation_help()
aliases["_abbr_help"] = lambda args, **kwargs: abbreviation_help_alias(
    wes_abbreviations.XONSH_ABBREVIATIONS, args, **kwargs
)


def _abbr_list_alias(args, stdout=None, spec=None):
    # import rich
    # rich.inspect(stdout, console=get_console()) # FYI stdout from xonsh is _io.TextIOWrapper
    # rich.inspect(spec, console=get_console())
    use_color = spec is not None and spec.last_in_pipeline
    console = Console(file=stdout, force_terminal=use_color)
    return abbreviation_list_alias(
        args, console
    )


aliases["_abbr_list"] = _abbr_list_alias

_wes_abbreviation_expander = XonshAbbreviationExpander(wes_abbreviations.XONSH_ABBREVIATIONS)


@non_exclusive_completer
@contextual_command_completer
def _wes_abbreviation_completer(command):
    log.info(f"{command=}")
    context = context_from_completion(
        command.prefix + command.suffix,
        len(command.prefix),
        command,
    )
    log.info(f'{context=}')
    return (
        RichCompletion(
            trigger,
            prefix_len=len(command.prefix),
            description=expansion,
            append_space=False,
            provider="abbreviation",
        )
        for trigger, expansion in abbreviation_completion_candidates(
            wes_abbreviations.XONSH_ABBREVIATIONS, context
        )
    )


add_one_completer("wes_abbreviations", _wes_abbreviation_completer, "start")
install_abbreviation_completion_order()


# Enhanced keyboard protocols encode Alt-Shift-A as one CSI sequence instead
# of the legacy Escape + A pair Prompt Toolkit expects.
for _abbr_picker_codepoint in (ord("A"), ord("a")):
    ansi_escape_sequences.ANSI_SEQUENCES[
        f"\x1b[{_abbr_picker_codepoint};4u"
    ] = (Keys.Escape, "A")
    ansi_escape_sequences.ANSI_SEQUENCES[
        f"\x1b[27;4;{_abbr_picker_codepoint}~"
    ] = (Keys.Escape, "A")
_IS_PREFIX_OF_LONGER_MATCH_CACHE.clear()


def _run_abbreviation_picker(rows, query):
    completed = subprocess.run(
        [
            "fzf",
            "--height",
            "50%",
            "--border",
            "--delimiter=\t",
            "--with-nth=1,2",
            "--accept-nth=1",
            "--header",
            "Choose trigger  |  then Space expands  |  Enter runs",
            "--query",
            query,
        ],
        input="".join(f"{row}\n" for row in rows),
        stdout=subprocess.PIPE,
        text=True,
        env=@.env.detype(),
    )
    return completed.stdout.rstrip("\n") if completed.returncode == 0 else None


async def _abbreviation_picker_handler(event):
    buffer = event.current_buffer
    context = _wes_abbreviation_expander.context(buffer)
    if context is None:
        return
    rows = abbreviation_picker_rows(wes_abbreviations.XONSH_ABBREVIATIONS, context)
    selected = await run_in_terminal(
        lambda: _run_abbreviation_picker(rows, context.token)
    )
    if selected:
        buffer.text, buffer.cursor_position = apply_abbreviation_selection(
            buffer.text,
            context.token_start,
            context.token_end,
            selected,
        )
    event.app.invalidate()


def _expand_xonsh_abbreviation(buffer, *, space=False):
    # A declined match still permits normal typing. A failed callback must
    # leave the trigger editable, including when Enter initiated expansion.
    try:
        if space:
            expand_abbreviation_on_space(buffer, _wes_abbreviation_expander)
        else:
            _wes_abbreviation_expander.expand(buffer)
    except AbbreviationExpansionError as error:
        message = str(error)
        run_in_terminal(lambda: Console(stderr=True).print(
            message, style="bold red", markup=False, highlight=False
        ))
        return False
    return True


@events.on_ptk_create
def _wes_abbreviation_keybindings(bindings, **_):
    _insert_mode = ViInsertMode() | EmacsInsertMode()
    bindings.add("escape", "A", filter=_insert_mode)(
        _abbreviation_picker_handler
    )

    @bindings.add(" ")
    def _expand_abbreviation_on_space(event):
        # Prompt Toolkit snapshots once before this handler, so replacement and
        # delimiter insertion are undone together.
        _expand_xonsh_abbreviation(event.current_buffer, space=True)

    _submit_filter = (
        _insert_mode
        & ~IsSearching()
        & ~should_confirm_completion
        # Event handlers are not ordered: let voice own Enter whenever its
        # preview can be accepted, regardless of which binding registered last.
        & ~Condition(lambda: globals().get("_voice_preview_has_command", lambda: False)())
    )

    @bindings.add("c-j", filter=_submit_filter, eager=True)
    @bindings.add("c-m", filter=_submit_filter, eager=True)
    def _expand_abbreviation_on_enter(event):
        if _expand_xonsh_abbreviation(event.current_buffer):
            carriage_return(event.current_buffer, event.cli)
