from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from wes.ai import web


@pytest.fixture
def site():
    paths = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/card")
                self.end_headers()
                return
            self.send_response(401 if self.path == "/private" else 200)
            self.send_header(
                "Content-Type",
                "text/html" if self.path == "/card" else "application/json",
            )
            self.end_headers()
            self.wfile.write(
                b"<main><h1>Settings</h1><pre><code>effort = 'high'</code></pre></main>"
                if self.path == "/card"
                else b'{"ok":true}'
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", paths
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_tool_python_handoff(site, monkeypatch):
    url, paths = site
    calls = []

    def embed(texts):
        calls.extend(texts)
        return [[1] for text in texts]

    monkeypatch.setattr(web.client, "embed", embed)
    monkeypatch.setattr(web.client, "embed_query", lambda *args: [1])
    monkeypatch.setattr(web.client, "rerank", lambda docs, *args: [1] * len(docs))
    result = web.preview(url + "/redirect", "effort")
    card = web.responses[result.split()[0]]
    assert card.url.endswith("/card") and card.raw.startswith(b"<main>")
    assert "effort" in result and "```" in card.markdown
    assert f"## {card.url}:1-" in result
    assert "\n````md\n" in result and result.endswith("\n````")
    count = len(calls)
    assert web.grep_docs(card, "configuration")[0].source == card.url
    assert len(calls) == count and paths == ["/redirect", "/card"]
    assert "HTTP 401" in web.preview(url + "/private")
    assert web.last.json() == {"ok": True} and web.responses[card.id] is card
    monkeypatch.setattr(web, "INDEX_LIMIT", 2)
    assert "allow_large" in web.preview(url + "/card", "effort")
    assert web.last.raw == card.raw
    monkeypatch.setattr(web, "DOWNLOAD_LIMIT", 2)
    with pytest.raises(ValueError, match="download"):
        web.fetch(url + "/card")
