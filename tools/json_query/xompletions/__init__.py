"""Native Xonsh completion for json_query.

Completes the jq-style expression argument by deriving candidate keys from
the JSON file on disk (an explicit file argument or a discovered default like
``package.json``). It also offers the jq operator words and bracket access
completions (``.["partial``, ``[index]``, and ``[]`` iteration).
"""


def xonsh_complete(ctx):
    from ..json_query import xonsh_complete as _complete

    yield from _complete(ctx)
