"""Retrieval.

The model-facing `slop_grep` tool queries the semantic-grep-lab search
index through the `slop_grep` CLI. The `/rag` prompt attachment and the
shell `semantic_grep` command keep sharing one repo-scoped ask_ls
connection.
"""

import argparse
import atexit
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread

from clanker_attachments import repo_root

DEFAULT_INSTRUCTION = "Find code relevant to this request"

SLOP_GREP_BIN = Path.home() / ".local/bin/slop_grep"
SLOP_GREP_TIMEOUT = 60
SLOP_GREP_MAX_CHARS = 2000
SLOP_GREP_MAX_TOTAL_CHARS = 8000
SLOP_GREP_MAX_LIMIT = 10


class RetrievalError(RuntimeError):
    pass


def indexed_repo():
    root = repo_root()
    return root if root is not None and (root / ".rag").is_dir() else None


def slop_grep_argv(query, limit, *, options=(), root=None, traces=False, prefer_root=None):
    """Build the CLI argv for a model search.

    The query is plain text. Only validated parameters can select options.
    An explicit alias or global scope overrides the preferred Git root.
    """
    if not isinstance(limit, int) or not 1 <= limit <= SLOP_GREP_MAX_LIMIT:
        raise RetrievalError(f"Limit must be between 1 and {SLOP_GREP_MAX_LIMIT}")
    terms = query.strip()
    if not terms:
        raise RetrievalError("A search query is required")
    if terms[0] in "/-":
        raise RetrievalError("Set options through tool parameters; the query is plain text")
    if root is not None:
        root = str(root).strip()
        if root != "global" and not re.fullmatch(r"[A-Za-z0-9_-]+", root):
            raise RetrievalError(f"root must be an alias like 'global' or name, got {root!r}")
    argv = ["--json"]
    if traces:
        argv.append("--traces")
    argv.append("--limit")
    argv.append(str(limit))
    if prefer_root is not None and root is None:
        argv.extend(["--prefer-root", str(prefer_root)])
    argv.append("--")
    if root is not None and root != "global":
        argv.append(f"/root:{root}")
    argv.extend(options)
    argv.append(terms)
    return argv


def run_slop_grep(argv):
    """Run slop_grep via subprocess and return its JSON rows."""
    try:
        completed = subprocess.run(
            [str(SLOP_GREP_BIN), *argv],
            capture_output=True, text=True, timeout=SLOP_GREP_TIMEOUT, check=False,
            start_new_session=True,
        )
    except FileNotFoundError:
        raise RetrievalError(f"slop_grep is not installed at {SLOP_GREP_BIN}")
    except subprocess.TimeoutExpired:
        raise RetrievalError(f"slop_grep timed out after {SLOP_GREP_TIMEOUT}s")
    except OSError as error:
        raise RetrievalError(f"Could not run slop_grep: {error}") from error
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise RetrievalError(f"slop_grep failed: {detail or completed.returncode}")
    try:
        rows = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RetrievalError(f"slop_grep returned invalid JSON: {error}") from error
    if not isinstance(rows, list):
        raise RetrievalError("slop_grep returned unexpected JSON")
    return rows


def format_slop_grep_rows(rows, *, max_chars=SLOP_GREP_MAX_CHARS,
                          max_total=SLOP_GREP_MAX_TOTAL_CHARS):
    """Render JSON rows as cited excerpts: location, line or timestamps, score, text."""
    formatted = []
    total = 0
    for row in rows:
        try:
            where = Path(row["root"]) / row["path"]
        except (KeyError, TypeError, ValueError):
            continue
        position = ""
        if "line" in row:
            end = row.get("end_line")
            position = f":{row['line']}" + (f"-{end}" if end not in (None, row["line"]) else "")
        elif "start" in row:
            position = f" @{row['start']}-{row['end']}s"
        source = row.get("model", "?")
        if row.get("modality"):
            source += f"/{row['modality']}"
        text = str(row.get("text") or "")
        if len(text) > max_chars:
            text = text[:max_chars] + "[...]"
        scores = f"{source} {row.get('score', 0):.3f}"
        if row.get("rerank_score") is not None:
            scores += f" → {row['reranker']} {row['rerank_score']:.3f}"
        block = f"{where}{position} [{scores}]\n{text}"
        remaining = max_total - total - (2 if formatted else 0)
        if len(block) > remaining:
            marker = "[...more matches omitted]"
            if remaining >= len(marker):
                formatted.append(marker)
            break
        formatted.append(block)
        total = max_total - remaining + len(block)
    return "\n\n".join(formatted) or "No matches."


def make_slop_grep_tool():
    from langchain_core.tools import tool

    @tool
    def slop_grep(
        query: str,
        limit: int = 5,
        traces: bool = False,
        model: str | None = None,
        reranker: str | None = None,
        domain: str | None = None,
        kind: str | None = None,
        root: str | None = None,
    ) -> str:
        """Search indexed files by meaning. Returns paths, lines or timestamps, scores and excerpts.

        Use plain query text without flags or slash commands. Defaults to the current
        Git repo if indexed, otherwise all roots. Use root="knowledge" for notes,
        another configured alias, or "global" for all roots. Only set traces=true
        when explicitly asked to search the separate trace collection.
        Optional filters are domain and kind (text/image/video/audio/fused).
        Text supports model (jina by default or qwen) and reranker (jina/qwen).
        """
        try:
            options = []
            if model is not None:
                if model not in ("jina", "qwen"):
                    raise RetrievalError(f"Unknown model: {model}")
                options.append(f"/{model}")
            if reranker is not None:
                if reranker not in ("jina", "qwen"):
                    raise RetrievalError(f"Unknown reranker: {reranker}")
                options.append("/rj" if reranker == "jina" else "/rq")
            if kind is not None:
                if kind not in ("text", "image", "video", "audio", "fused"):
                    raise RetrievalError(f"Unknown search kind: {kind}")
                options.append(f"/{kind}")
            if domain is not None:
                if not re.fullmatch(r"[A-Za-z0-9_-]+", domain.strip() if isinstance(domain, str) else ""):
                    raise RetrievalError(f"Unknown domain: {domain}")
                options.append(f"/domain:{domain.strip()}")
            argv = slop_grep_argv(
                query, limit, options=options, root=root, traces=traces,
                prefer_root=repo_root() if root is None else None,
            )
            return format_slop_grep_rows(run_slop_grep(argv))
        except RetrievalError as error:
            return f"slop_grep unavailable: {error}"[:SLOP_GREP_MAX_TOTAL_CHARS]

    return slop_grep


@dataclass(frozen=True)
class Snippet:
    path: Path
    start: int
    end: int
    text: str
    kind: str | None = None
    start_column: int | None = None
    end_column: int | None = None

    @property
    def location(self):
        return f"{self.path}:{self.start}-{self.end}"


class LanguageServer:
    def __init__(self, root):
        checkout = Path.home() / "repos/github/g0t4/ask-openai.nvim"
        self.root = root
        self.responses = Queue()
        self.request_id = 0
        self.process = subprocess.Popen(
            [checkout / ".venv/bin/python", "-m", "language_server"],
            cwd=checkout / "lua/ask-openai/rag",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            start_new_session=True,
        )
        Thread(target=self._read_responses, daemon=True).start()

    def _read_responses(self):
        try:
            stream = self.process.stdout
            while header := stream.readline():
                headers = {}
                while header.strip():
                    key, value = header.split(b":", 1)
                    headers[key.lower()] = value.strip()
                    header = stream.readline()
                message = json.loads(stream.read(int(headers[b"content-length"])))
                if "id" in message and "method" not in message:
                    self.responses.put(message)
        except (OSError, ValueError, KeyError):
            pass
        finally:
            self.responses.put(None)

    def _send(self, method, params, request_id=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        body = json.dumps(message).encode()
        self.process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        self.process.stdin.flush()

    def request(self, method, params):
        self.request_id += 1
        self._send(method, params, self.request_id)
        try:
            response = self.responses.get(timeout=30)
        except Empty as error:
            raise RetrievalError(f"Language server timed out during {method}") from error
        if response is None or response["id"] != self.request_id:
            raise RetrievalError("Lost connection to the retrieval language server")
        if "error" in response:
            raise RetrievalError(response["error"]["message"])
        return response["result"]

    def initialize(self):
        uri = self.root.as_uri()
        self.request("initialize", {
            "processId": os.getpid(),
            "rootUri": uri,
            "workspaceFolders": [{"uri": uri, "name": self.root.name}],
            "capabilities": {},
        })
        self._send("initialized", {})

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()


_server = None
_lock = Lock()


@atexit.register
def _close_server():
    global _server
    if _server is not None:
        _server.close()
        _server = None


def query_language_server(
    root, query, instruct=DEFAULT_INSTRUCTION, *, domain="GLOBAL",
    trace_source="semantic-grep-cli",
):
    if root is None:
        raise RetrievalError("The current Git repo needs a .rag index")
    if not query.strip():
        raise RetrievalError("A search query is required")

    if domain.upper() == "GLOBAL":
        scope = {"domains": "GLOBAL"}
    else:
        domain = domain.casefold()
        domains = sorted(path.parent.name for path in (root / ".rag").glob("*/vectors.index"))
        if domain not in domains:
            available = ", ".join(domains) or "(none)"
            raise RetrievalError(f"Unknown domain {domain!r}. Indexed domains: {available}")
        scope = {"vimFiletype": domain}
    global _server
    with _lock:
        try:
            if _server is None or _server.root != root or _server.process.poll() is not None:
                _close_server()
                _server = LanguageServer(root)
                _server.initialize()
            result = _server.request("workspace/executeCommand", {
                "command": "semantic_grep",
                "arguments": [{
                    "query": query,
                    "instruct": instruct,
                    **scope,
                    "topK": 5,
                    "embedTopK": 20,
                    "trace_source": trace_source,
                }],
            })
        except (RetrievalError, OSError, KeyboardInterrupt) as error:
            _close_server()
            if isinstance(error, OSError):
                raise RetrievalError(str(error)) from error
            raise

    return result


def retrieve_snippets(
    root, query, instruct=DEFAULT_INSTRUCTION, *, domain="GLOBAL",
    trace_source="semantic-grep-cli",
):
    return result_snippets(root, query_language_server(
        root, query, instruct, domain=domain, trace_source=trace_source,
    ))


def result_snippets(root, result):
    if result.get("error"):
        raise RetrievalError(result["error"])
    snippets = []
    for match in result["matches"]:
        path = (root / match["file"]).resolve()
        if not path.is_relative_to(root):
            continue
        start = match["start_line_base0"] + 1
        end = match["end_line_base0"] + 1
        snippets.append(Snippet(
            path.relative_to(root), start, end, match["text"],
            match.get("type"), match.get("start_column_base0"), match.get("end_column_base0"),
        ))
    return snippets


def format_snippets(snippets, *, max_chars=None):
    formatted = []
    for snippet in snippets:
        source = snippet.text
        if max_chars is not None and len(source) > max_chars:
            source = source[:max_chars] + "\n[truncated]"
        formatted.append(f"{snippet.location}\n{source}")
    return "\n\n".join(formatted) or "No matches in this repo."


def retrieve(
    root, query, instruct=DEFAULT_INSTRUCTION, *, domain="GLOBAL",
    trace_source="semantic-grep-cli",
):
    return format_snippets(
        retrieve_snippets(
            root, query, instruct, domain=domain, trace_source=trace_source,
        ),
        max_chars=2000,
    )


def compare_snippet(root, snippet):
    try:
        path = (root / snippet.path).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return "[Current file unavailable]"
        with path.open(encoding="utf-8", errors="ignore") as source:
            lines = source.readlines()[snippet.start - 1:snippet.end]
    except OSError:
        return "[Current file unavailable]"

    if snippet.kind == "ts" and lines:
        last = snippet.end - snippet.start
        lines = [
            line.encode()[
                snippet.start_column if index == 0 else None:
                snippet.end_column if index == last else None
            ].decode(errors="replace")
            for index, line in enumerate(lines)
        ]

    diff = list(unified_diff(
        snippet.text.splitlines(), "".join(lines).splitlines(),
        fromfile=f"index/{snippet.location}", tofile=f"working tree/{snippet.location}",
        lineterm="",
    ))
    if not diff:
        return ""
    label = "[Indexed chunk differs from current file]"
    if snippet.kind == "uncovered":
        label += " (the index may omit syntax chunks from these lines)"
    return "\n".join([label, *diff])


def print_snippets(snippets, stdout, *, compare_root=None):
    comparisons = [
        compare_snippet(compare_root, snippet) if compare_root is not None else ""
        for snippet in snippets
    ]
    if not snippets or not stdout.isatty() or "NO_COLOR" in os.environ:
        if not any(comparisons):
            print(format_snippets(snippets), file=stdout)
            return
        blocks = [
            "\n".join(part for part in (format_snippets([snippet]), comparison) if part)
            for snippet, comparison in zip(snippets, comparisons)
        ]
        print("\n\n".join(blocks), file=stdout)
        return

    from rich.console import Console
    from rich.text import Text
    from wes.syntax import load_palette
    from wes.syntax.highlighting import highlight_source
    from wes.syntax.neovim_highlight import NeovimSession

    console = Console(file=stdout, force_terminal=True)
    colors = load_palette()
    with NeovimSession() as session:
        for index, (snippet, comparison) in enumerate(zip(snippets, comparisons)):
            if index:
                print(file=stdout)
            heading = Text.assemble(
                (str(snippet.path), "bold"), (f":{snippet.start}-{snippet.end}", "dim")
            )
            console.print(heading, soft_wrap=True)
            colored = highlight_source(
                snippet.text, filename=snippet.path, colors=colors, session=session
            ).ansi()
            stdout.write(colored)
            if not colored.endswith("\n"):
                stdout.write("\n")
            if comparison:
                console.print(Text(comparison, style="yellow"), soft_wrap=True)


def semantic_grep_command(args, stdout=None, stderr=None):
    if args and args[0] == "--screens":
        try:
            result = subprocess.run([str(SLOP_GREP_BIN), *args], capture_output=True, text=True)
        except OSError as error:
            print(f"slop_grep: {error}", file=stderr or sys.stderr)
            return 1
        print(result.stdout, end="", file=stdout or sys.stdout)
        print(result.stderr, end="", file=stderr or sys.stderr)
        return result.returncode
    parser = argparse.ArgumentParser(
        prog="semantic_grep", description="Search the current Git repo's semantic index.",
        epilog="Local screenshots in Xonsh: sg --screens time for a break | sg --screens --refresh",
    )
    parser.add_argument("query", help="Search text")
    parser.add_argument("instruct", nargs="?", default=DEFAULT_INSTRUCTION, help="Optional retrieval instruction")
    parser.add_argument("--domain", default="GLOBAL", help="Indexed domain name, such as py (default: GLOBAL)")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="Dump the language server result as JSON")
    output.add_argument("--diff", action="store_true", help="Compare indexed chunks with the current files")
    try:
        options = parser.parse_args(args)
    except SystemExit as error:
        return error.code
    try:
        root = indexed_repo()
        if options.json:
            result = query_language_server(root, options.query, options.instruct, domain=options.domain)
            json.dump(result, stdout or sys.stdout, indent=2, ensure_ascii=False)
            print(file=stdout)
            return int(bool(result.get("error")))
        snippets = retrieve_snippets(root, options.query, options.instruct, domain=options.domain)
    except RetrievalError as error:
        print(f"semantic_grep: {error}", file=stderr or sys.stderr)
        return 1
    print_snippets(snippets, stdout or sys.stdout, compare_root=root if options.diff else None)
    return 0
