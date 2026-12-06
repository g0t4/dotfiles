"""Native Xonsh completion for wes-diff."""

COMMAND = "wes-diff"


def xonsh_complete(ctx):
    from pathlib import Path

    from xonsh.cli_utils import ArgparseCompleter

    from ....wes.diff.__main__ import build_parser
    from ....wes.diff.catalog import replay_names

    args = [arg.value for arg in ctx.args[1:ctx.arg_index]]
    prefix = ctx.prefix
    replay_options = ("--replay", "--compare-case-viewers", "--replay-all")
    stem = next((option + "=" for option in replay_options if prefix.startswith(option + "=")), "")
    if stem or (args and args[-1] in replay_options):
        root = None
        for index, arg in enumerate(args):
            if arg.startswith("--cases-dir="):
                root = Path(arg.partition("=")[2]).expanduser()
            elif arg == "--cases-dir" and index + 1 < len(args):
                root = Path(args[index + 1]).expanduser()
        yield from (stem + name for name in replay_names(root) if (stem + name).startswith(prefix))
        return
    yield from ArgparseCompleter(build_parser(), command=ctx).complete()
