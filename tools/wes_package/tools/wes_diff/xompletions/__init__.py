"""Native Xonsh completion for wes-diff."""

COMMAND = "wes-diff"


def xonsh_complete(ctx):
    from pathlib import Path

    from xonsh.cli_utils import ArgparseCompleter

    from ....wes.diff.__main__ import build_parser
    from ....wes.diff.catalog import replay_names

    args = [arg.value for arg in ctx.args[1:ctx.arg_index]]
    prefix = ctx.prefix
    if prefix.startswith("--replay=") or (args and args[-1] == "--replay"):
        root = None
        for index, arg in enumerate(args):
            if arg.startswith("--cases-dir="):
                root = Path(arg.partition("=")[2]).expanduser()
            elif arg == "--cases-dir" and index + 1 < len(args):
                root = Path(args[index + 1]).expanduser()
        stem = "--replay=" if prefix.startswith("--replay=") else ""
        yield from (stem + name for name in replay_names(root) if (stem + name).startswith(prefix))
        return
    yield from ArgparseCompleter(build_parser(), command=ctx).complete()
