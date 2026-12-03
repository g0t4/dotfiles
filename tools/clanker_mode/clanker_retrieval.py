"""Share one repo-scoped ask_ls connection between prompt and tool retrieval."""

import argparse
import atexit
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread

from clanker_attachments import repo_root


DEFAULT_INSTRUCTION = "Find code relevant to this request"


class RetrievalError(RuntimeError):
    pass


def indexed_repo():
    root = repo_root()
    return root if root is not None and (root / ".rag").is_dir() else None


@dataclass(frozen=True)
class Snippet:
    path: Path
    start: int
    end: int
    text: str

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


def query_language_server(root, query, instruct=DEFAULT_INSTRUCTION, *, domain="GLOBAL"):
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
                }],
            })
        except (RetrievalError, OSError, KeyboardInterrupt) as error:
            _close_server()
            if isinstance(error, OSError):
                raise RetrievalError(str(error)) from error
            raise

    return result


def retrieve_snippets(root, query, instruct=DEFAULT_INSTRUCTION, *, domain="GLOBAL"):
    return result_snippets(root, query_language_server(root, query, instruct, domain=domain))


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
        snippets.append(Snippet(path.relative_to(root), start, end, match["text"]))
    return snippets


def format_snippets(snippets, *, max_chars=None):
    formatted = []
    for snippet in snippets:
        source = snippet.text
        if max_chars is not None and len(source) > max_chars:
            source = source[:max_chars] + "\n[truncated]"
        formatted.append(f"{snippet.location}\n{source}")
    return "\n\n".join(formatted) or "No matches in this repo."


def retrieve(root, query, instruct=DEFAULT_INSTRUCTION, *, domain="GLOBAL"):
    return format_snippets(
        retrieve_snippets(root, query, instruct, domain=domain), max_chars=2000
    )


def print_snippets(snippets, stdout):
    if not snippets or not stdout.isatty() or "NO_COLOR" in os.environ:
        print(format_snippets(snippets), file=stdout)
        return

    from rich.console import Console
    from rich.text import Text

    from wes.syntax import load_palette
    from wes.syntax.highlighting import highlight_source
    from wes.syntax.neovim_highlight import NeovimSession

    console = Console(file=stdout, force_terminal=True)
    colors = load_palette()
    with NeovimSession() as session:
        for index, snippet in enumerate(snippets):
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


def make_semantic_grep_tool(root):
    from langchain_core.tools import tool

    @tool
    def semantic_grep(query: str, instruct: str = DEFAULT_INSTRUCTION) -> str:
        """Search the current repo's index by meaning and return ranked code excerpts with locations."""
        try:
            return retrieve(root, query, instruct)
        except RetrievalError as error:
            return f"Semantic grep unavailable: {error}"

    return semantic_grep


def semantic_grep_command(args, stdout=None, stderr=None):
    parser = argparse.ArgumentParser(prog="semantic_grep", description="Search the current Git repo's semantic index.")
    parser.add_argument("query", help="Search text")
    parser.add_argument("instruct", nargs="?", default=DEFAULT_INSTRUCTION, help="Optional retrieval instruction")
    parser.add_argument("--domain", default="GLOBAL", help="Indexed domain name, such as py (default: GLOBAL)")
    parser.add_argument("--json", action="store_true", help="Dump the language server result as JSON")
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
    print_snippets(snippets, stdout or sys.stdout)
    return 0
