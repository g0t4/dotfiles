"""Shell-local HTTP responses and on-demand passage retrieval."""

import json
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import count
from pathlib import Path

import httpx

from .retrieval import QwenRetrieval

DOWNLOAD_LIMIT = 64 * 1024**2
INDEX_LIMIT = 2 * 1024**2
OUTPUT_LIMIT = 16000
responses = {}
_response_numbers = count(1)
last = None
_store = tempfile.TemporaryDirectory(prefix="clanker-web-")
client = QwenRetrieval()


@dataclass
class Response:
    id: str
    url: str
    status: int
    content_type: str
    encoding: str
    _path: Path

    @property
    def raw(self):
        return self._path.read_bytes()

    @property
    def text(self):
        return self.raw.decode(self.encoding, errors="replace")

    def json(self):
        return json.loads(self.raw)

    @cached_property
    def markdown(self):
        if "html" in self.content_type.lower():
            from markdownify import markdownify
            from bs4 import BeautifulSoup

            soup = BeautifulSoup(self.text, "html.parser")
            for tag in soup.select("nav, script, style"):
                tag.decompose()
            return markdownify(
                str(soup.select_one("main, article") or soup), heading_style="ATX"
            )
        return self.text


def fetch(url):
    global last
    identifier = f"web-{next(_response_numbers)}"
    path = Path(_store.name) / identifier
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=30) as reply:
            with path.open("xb") as out:
                for block in reply.iter_bytes(chunk_size=65536):
                    if out.tell() + len(block) > DOWNLOAD_LIMIT:
                        raise ValueError("Decoded download exceeds DOWNLOAD_LIMIT")
                    out.write(block)
            result = Response(
                identifier,
                str(reply.url),
                reply.status_code,
                reply.headers.get("content-type", ""),
                reply.encoding or "utf-8",
                path,
            )
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    responses[identifier] = last = result
    return result


@dataclass(frozen=True)
class Match:
    source: str
    heading: str
    start: int
    end: int
    text: str
    score: float = 0


def _chunks(source, text):
    lines = text.splitlines()
    headings = []
    start = size = 0
    fence = ""
    for i, line in enumerate(lines):
        heading = None if fence else re.match(r"^(#{1,6})\s+(.+)", line)
        if i > start and (
            heading or size >= 4000 or (size >= 1800 and not fence and not line.strip())
        ):
            yield Match(
                source,
                " / ".join(h for _, h in headings),
                start + 1,
                i,
                "\n".join(lines[start:i]),
            )
            start, size = i, 0
        if heading:
            level = len(heading[1])
            headings = [(n, h) for n, h in headings if n < level] + [
                (level, heading[2])
            ]
        delimiter = re.match(r"^\s*(`{3,}|~{3,})", line)
        if delimiter:
            if not fence:
                fence = delimiter[1]
            elif delimiter[1].startswith(fence):
                fence = ""
        size += len(line) + 1
    if start < len(lines):
        yield Match(
            source,
            " / ".join(h for _, h in headings),
            start + 1,
            len(lines),
            "\n".join(lines[start:]),
        )


_vectors = {}


def grep_docs(
    docs,
    query,
    instruct="Find passages answering the question",
    *,
    top_k=5,
    allow_large=False,
):
    if top_k < 1:
        raise ValueError("top_k must be positive")
    if not isinstance(docs, Mapping):
        docs = {getattr(docs, "url", "document"): docs}
    chunks = []
    total = 0
    for name, document in docs.items():
        text = document.markdown if isinstance(document, Response) else document
        total += len(text.encode())
        if total > INDEX_LIMIT and not allow_large:
            raise ValueError(
                f"{total} bytes exceeds INDEX_LIMIT. Select sections or pass allow_large=True."
            )
        chunks.extend(_chunks(name, text))
    if not chunks:
        return []
    passages = [f"{c.heading}\n{c.text}" for c in chunks]
    missing = list(dict.fromkeys(p for p in passages if p not in _vectors))
    _vectors.update(zip(missing, client.embed(missing), strict=True))
    vector = client.embed_query(query, instruct)

    def similarity(index):
        return sum(
            a * b for a, b in zip(vector, _vectors[passages[index]], strict=True)
        )

    candidates = sorted(range(len(chunks)), key=similarity, reverse=True)[: top_k * 3]
    scores = client.rerank([passages[i] for i in candidates], query, instruct)
    ranked = [
        replace(chunks[i], score=s) for i, s in zip(candidates, scores, strict=True)
    ]
    return sorted(ranked, key=lambda c: c.score, reverse=True)[:top_k]


def _format_matches(matches, language):
    blocks = [f"# Semantic Grep matches: {len(matches)}"]
    remaining = OUTPUT_LIMIT - len(blocks[0])
    for match in matches:
        heading = f"## {match.source}:{match.start}-{match.end}"
        if match.heading:
            heading += f" — {match.heading}"
        heading += f" [rerank: {match.score:.1%}]"
        longest = max((len(run) for run in re.findall(r"`+", match.text)), default=0)
        fence = "`" * max(3, longest + 1)
        prefix = f"{heading}\n\n{fence}{language}\n"
        suffix = f"\n{fence}"
        room = remaining - len(prefix) - len(suffix) - 2
        if room < len(match.text):
            marker = "\n[truncated]"
            if room > len(marker):
                blocks.append(
                    prefix + match.text[: room - len(marker)] + suffix + marker
                )
            else:
                blocks.append("[truncated]")
            break
        blocks.append(prefix + match.text + suffix)
        remaining -= len(blocks[-1]) + 2
    return "\n\n".join(blocks)


def preview(url, query=None):
    response = fetch(url)
    header = (
        f"{response.id} HTTP {response.status} {response.url} {response.content_type}\n"
    )
    try:
        if query:
            language = "json" if "json" in response.content_type else "md"
            return header + "\n" + _format_matches(grep_docs(response, query), language)
        else:
            body = response.markdown
    except Exception as error:
        body = f"{type(error).__name__}: {error}"
    return (
        header
        + body[:OUTPUT_LIMIT]
        + ("\n[truncated]" if len(body) > OUTPUT_LIMIT else "")
    )
