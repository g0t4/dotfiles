"""Native Xonsh completion for toml_query.

Completes the dotted-path argument by deriving candidate keys from the TOML
file on disk (an explicit file argument or a discovered default like
``pyproject.toml``), and offers the ``keys`` operation word.
"""


def xonsh_complete(ctx):
    from ..toml_query import xonsh_complete as _complete

    yield from _complete(ctx)
