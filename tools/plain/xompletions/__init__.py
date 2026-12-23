"""Native Xonsh completion for plain."""


def xonsh_complete(ctx):
    from xonsh.cli_utils import ArgparseCompleter

    from ..plain import build_parser

    yield from ArgparseCompleter(build_parser(), command=ctx).complete()
