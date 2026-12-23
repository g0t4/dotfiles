"""Extract backend/model/host/port details from compute-process cmdlines.

Recognized backends: ``llama-server``, ``vllm``, ``sglang``, ``basalt``.
Anything else is
returned as ``None`` so the UI can show a recognizable process only when we
actually know what it is.  Fields that can't be found are simply ``None`` too,
so a missing port override means port is "n/a" rather than guessed.
"""

import re

BACKEND_LLAMA_SERVER = "llama-server"
BACKEND_VLLM = "vllm"
BACKEND_SGLANG = "sglang"
BACKEND_BASALT = "basalt"

# The binary/namespace token at the start (or sole) command of a backend.
# A leading "/" or "^" keeps us from matching a plain argument that mentions it.
_LLAMA_BIN = re.compile(r"(^|/)llama-server$")
_VLLM_BIN = re.compile(r"(^|/)vllm$")
_VLLM_IMG = re.compile(r"vllm/")
_SGLANG = re.compile(r"(^|/)sglang(?:\.\w+)?$")
_BASALT_BIN = re.compile(r"(^|/)basalt(?:\.exe)?$")
_BASALT_SERVE_MODULE = re.compile(r"(^|/)serve\.server$")


def tokenize(cmdline):
    """Yield ``(token, start, end)`` for the shell words of a cmdline."""
    for m in re.finditer(r'"[^"]*"|\'[^\']*\'|\S+', cmdline):
        yield (m.group(0), m.start(), m.end())


def detect_backend(cmdline):
    """Return the backend name, or ``None`` if the command isn't one we know."""
    words = [w for w, _, _ in tokenize(cmdline)]
    if any(_LLAMA_BIN.search(w) for w in words):
        return BACKEND_LLAMA_SERVER
    if any(_BASALT_BIN.search(w) for w in words):
        return BACKEND_BASALT
    if any(_BASALT_SERVE_MODULE.search(w) for w in words):
        return BACKEND_BASALT
    has_bin = any(_VLLM_BIN.search(w) for w in words)
    has_img = any(_VLLM_IMG.search(w) for w in words)
    has_serve = "serve" in words
    if (has_bin and has_serve) or has_img:
        return BACKEND_VLLM
    if any(_SGLANG.search(w) for w in words):
        return BACKEND_SGLANG
    return None


def _flag_value(tokens, *names):
    """Return ``(value, start, end)`` for a ``--flag value`` or ``--flag=value``."""
    for i, (word, start, _) in enumerate(tokens):
        for name in names:
            if word == name:
                if i + 1 < len(tokens):
                    return tokens[i + 1]
                return None
            if word.startswith(name + "="):
                return (word[len(name) + 1:], start + len(name) + 1, start + len(word))
    return None


def _first_positional(tokens, start=0):
    """Return the first non-option token after ``start``."""
    for i in range(start, len(tokens)):
        if not tokens[i][0].startswith("-"):
            return tokens[i]
    return None


def _extract_model(tokens, backend):
    if backend == BACKEND_LLAMA_SERVER:
        return (
            _flag_value(tokens, "-hf", "--hf-repo")
            or _flag_value(tokens, "-m", "--model")
        )
    if backend == BACKEND_VLLM:
        served = _flag_value(tokens, "--served-model-name")
        if served:
            return served
        for i, (word, _, _) in enumerate(tokens):
            if word == "serve":
                return _first_positional(tokens, i + 1)
        for i, (word, _, _) in enumerate(tokens):
            if _VLLM_IMG.search(word):
                return _first_positional(tokens, i + 1)
        return _flag_value(tokens, "--model-path") or _flag_value(tokens, "-m", "--model")
    if backend == BACKEND_SGLANG:
        return (
            _flag_value(tokens, "--model-path")
            or _flag_value(tokens, "--model")
            or _flag_value(tokens, "-m")
        )
    if backend == BACKEND_BASALT:
        # The server form (python -m serve.server) carries the serving name
        # in --alias; the engine form (bin/basalt --serve) names the .basalt
        # file in --model.  Prefer the alias so the short view shows the
        # model name clients ask for.
        alias = _flag_value(tokens, "--alias")
        if alias:
            return alias
        model = _flag_value(tokens, "--model")
        if model:
            return model
        return _flag_value(tokens, "--config")
    return None


def _backend_span(tokens, backend):
    for word, start, end in tokens:
        if backend == BACKEND_LLAMA_SERVER and _LLAMA_BIN.search(word):
            return (start, end)
        if backend == BACKEND_VLLM and (_VLLM_BIN.search(word) or _VLLM_IMG.search(word)):
            return (start, end)
        if backend == BACKEND_SGLANG and _SGLANG.search(word):
            return (start, end)
        if backend == BACKEND_BASALT and _BASALT_BIN.search(word):
            return (start, end)
    if backend == BACKEND_BASALT:
        for word, start, end in tokens:
            if _BASALT_SERVE_MODULE.search(word):
                return (start, end)
    return None


def parse_process(cmdline):
    """Return ``(info, spans)`` for a cmdline.

    ``info`` is a dict with keys ``backend``, ``model``, ``host``, ``port``
    (values are ``None`` when unavailable).  ``spans`` is a list of
    ``(start, end, field)`` character spans to highlight in the cmdline.
    """
    tokens = list(tokenize(cmdline))
    backend = detect_backend(cmdline)
    if backend is None:
        return {"backend": None, "model": None, "host": None, "port": None}, []

    model = _extract_model(tokens, backend)
    host = _flag_value(tokens, "--host")
    port = _flag_value(tokens, "--port")
    info = {
        "backend": backend,
        "model": model[0] if model else None,
        "host": host[0] if host else None,
        "port": port[0] if port else None,
    }

    spans = []
    bspan = _backend_span(tokens, backend)
    if bspan:
        spans.append((bspan[0], bspan[1], "backend"))
    for field, found in (("model", model), ("host", host), ("port", port)):
        if found:
            spans.append((found[1], found[2], field))
    spans.sort()
    return info, spans


def extract_process_info(cmdline):
    """Return just the ``info`` dict for a cmdline (no spans)."""
    info, _ = parse_process(cmdline)
    return info


def highlight_cmdline(text, spans, style_map):
    """Apply ``(start, end, field)`` spans from ``parse_process`` to a rich ``Text``.

    ``style_map`` maps a field name to a rich style string.  Fields not in the
    map are left unstyled.  The ``text`` is edited in place and returned.
    """
    for start, end, field in spans:
        style = style_map.get(field)
        if style:
            text.stylize(style, start, end)
    return text
