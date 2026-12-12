from types import SimpleNamespace

from prompt_toolkit.document import Document

import clanker_retrieval as rag
from clanker_attachments import expand_attachments
from clanker_completion import ClankerReplCompleter


def test_prompt_and_tool_share_server_and_switch_roots(tmp_path, monkeypatch):
    roots = [tmp_path / name for name in ("one", "two")]
    for root in roots:
        (root / ".rag/py").mkdir(parents=True)
        (root / ".rag/py/vectors.index").touch()
        (root / ".git").touch()
        (root / "subdir").mkdir()

    servers = []

    class Server:
        def __init__(self, root):
            self.root = root
            self.closed = False
            self.process = SimpleNamespace(poll=lambda: None)
            self.requests = []
            servers.append(self)

        def initialize(self):
            pass

        def close(self):
            self.closed = True

        def request(self, method, params):
            assert method == "workspace/executeCommand"
            assert params["command"] == "semantic_grep"
            self.requests.extend(params["arguments"])
            return {"matches": [
                {"file": str(file), "start_line_base0": 0, "end_line_base0": 2, "text": snippet}
                for file, snippet in (
                    (self.root / "result.py", "relevant code"),
                    (tmp_path / "external.py", "external code"),
                )
            ]}

    monkeypatch.setattr(rag, "LanguageServer", Server)
    monkeypatch.setattr(rag, "_server", None)
    monkeypatch.chdir(roots[0] / "subdir")
    assert expand_attachments("Where is the entry point?") == "Where is the entry point?"
    assert servers == []
    [candidate] = ClankerReplCompleter(tmp_path).get_completions(Document("Please /ra"), None)
    assert candidate.text == "/rag"

    expanded = expand_attachments("/rag Where is the entry point? /rag")
    assert expanded.startswith("Where is the entry point?\n\n")
    assert expanded.endswith("result.py:1-3\nrelevant code")
    assert len(servers[0].requests) == 1

    tool = rag.make_semantic_grep_tool(rag.indexed_repo())
    assert "result.py:1-3" in tool.invoke({"query": "follow-up", "instruct": "Find the CLI"})
    assert len(servers) == 1
    assert [request["query"] for request in servers[0].requests] == [
        "Where is the entry point?", "follow-up",
    ]
    assert [request["trace_source"] for request in servers[0].requests] == [
        "clanker-rag", "clanker-agent-tool",
    ]
    assert all(request["domains"] == "GLOBAL" for request in servers[0].requests)
    assert servers[0].requests[1]["instruct"] == "Find the CLI"

    monkeypatch.chdir(roots[1])
    assert rag.semantic_grep_command(["CLI", "Find dispatch", "--domain", "py"]) == 0
    assert servers[0].closed
    assert servers[1].root == roots[1]
    [request] = servers[1].requests
    assert request["vimFiletype"] == "py"
    assert request["instruct"] == "Find dispatch"
    assert request["trace_source"] == "semantic-grep-cli"
    assert "domains" not in request


def test_rag_without_index_continues_prompt(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    errors = []
    assert expand_attachments("/rag Explain this", on_error=errors.append) == "Explain this"
    assert errors == ["/rag unavailable: The current Git repo needs a .rag index"]


def test_indexed_turn_exposes_semantic_grep_to_model(shell, tmp_path, monkeypatch):
    from langchain_core.messages import AIMessage

    from clanker_mode import run_agent

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").touch()
    (tmp_path / ".rag").mkdir()
    queries = []

    def retrieve(root, query, instruct, *, trace_source):
        queries.append((root, query, instruct, trace_source))
        return "result.py:1-3\nRelevant code"

    monkeypatch.setattr(rag, "retrieve", retrieve)

    class Model:
        def bind_tools(self, tools):
            assert any(tool["function"]["name"] == "semantic_grep" for tool in tools)
            return self

        def invoke(self, messages):
            if messages[-1].type == "human":
                return AIMessage(content="", tool_calls=[{
                    "id": "search",
                    "name": "semantic_grep",
                    "args": {"query": "find dispatch"},
                }])
            assert messages[-1].content == "result.py:1-3\nRelevant code"
            return AIMessage(content="Found dispatch.")

    assert run_agent("Find the entry point", shell, model=Model(), trace_dir=tmp_path) == "Found dispatch."
    assert queries == [(
        tmp_path, "find dispatch", rag.DEFAULT_INSTRUCTION, "clanker-agent-tool",
    )]


def test_terminal_highlights_each_snippet_by_filename(monkeypatch):
    from io import StringIO
    from pathlib import Path

    from wes.syntax import highlighting

    class Terminal(StringIO):
        def isatty(self):
            return True

    calls = []

    def highlight(source, *, filename, colors, session):
        calls.append((source, filename, session))
        return SimpleNamespace(ansi=lambda: f"\x1b[31m{source}\x1b[0m")

    monkeypatch.setattr(highlighting, "highlight_source", highlight)
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    snippets = [
        rag.Snippet(Path("one.py"), 1, 1, "def one(): ..."),
        rag.Snippet(Path("two.lua"), 3, 4, "local two = 2"),
    ]
    terminal = Terminal()
    rag.print_snippets(snippets, terminal)
    assert [path for _, path, _ in calls] == [Path("one.py"), Path("two.lua")]
    assert calls[0][2] is calls[1][2]
    assert terminal.getvalue() == (
        "\x1b[1mone.py\x1b[0m\x1b[2m:1-1\x1b[0m\n\x1b[31mdef one(): ...\x1b[0m\n\n"
        "\x1b[1mtwo.lua\x1b[0m\x1b[2m:3-4\x1b[0m\n\x1b[31mlocal two = 2\x1b[0m\n"
    )

    for output in (StringIO(), Terminal()):
        if output.isatty():
            monkeypatch.setenv("NO_COLOR", "")
        rag.print_snippets(snippets, output)
        assert output.getvalue() == rag.format_snippets(snippets) + "\n"
    assert len(calls) == 2


def test_json_command_dumps_unmodified_server_result(monkeypatch, tmp_path):
    import json
    from io import StringIO

    monkeypatch.setattr(rag, "indexed_repo", lambda: tmp_path)
    result = {
        "matches": [{
            "file": str(tmp_path / "result.py"),
            "start_line_base0": 0,
            "rerank_score": 0.91,
            "text": "é" * 2500,
        }],
        "error": None,
    }

    def query(root, query, instruct, *, domain):
        assert (root, query, instruct, domain) == (tmp_path, "entry", "Find dispatch", "py")
        return result

    monkeypatch.setattr(rag, "query_language_server", query)
    args = ["--json", "entry", "Find dispatch", "--domain", "py"]
    output = StringIO()
    assert rag.semantic_grep_command(args, stdout=output) == 0
    assert json.loads(output.getvalue()) == result

    result = {"matches": [], "error": "Index unavailable"}
    output = StringIO()
    assert rag.semantic_grep_command(args, stdout=output) == 1
    assert json.loads(output.getvalue()) == result


def test_cli_prints_full_saved_chunk_while_model_keeps_excerpt_limit(monkeypatch):
    from io import StringIO
    from pathlib import Path

    source = "x" * 2500
    result = {"matches": [{
        "file": "source.py",
        "start_line_base0": 0,
        "end_line_base0": 0,
        "text": source,
    }]}
    monkeypatch.setattr(rag, "indexed_repo", lambda: Path.cwd())
    monkeypatch.setattr(rag, "query_language_server", lambda *args, **kwargs: result)

    output = StringIO()
    assert rag.semantic_grep_command(["query"], stdout=output) == 0
    assert output.getvalue() == f"source.py:1-1\n{source}\n"
    assert rag.retrieve(Path.cwd(), "query") == f"source.py:1-1\n{source[:2000]}\n[truncated]"


def test_diff_compares_recorded_lines_and_tree_sitter_byte_columns(tmp_path, monkeypatch):
    from io import StringIO

    monkeypatch.setattr(rag, "indexed_repo", lambda: tmp_path)
    (tmp_path / "source.py").write_text("header\né; new; tail\nfooter\n", encoding="utf-8")
    matches = [
        {"file": "source.py", "start_line_base0": 0, "end_line_base0": 0, "text": "header\n"},
        {
            "file": "source.py", "start_line_base0": 1, "end_line_base0": 1, "text": "old",
            "type": "ts", "start_column_base0": 4, "end_column_base0": 7,
        },
        {
            "file": "source.py", "start_line_base0": 1, "end_line_base0": 1, "text": "new",
            "type": "ts", "start_column_base0": 4, "end_column_base0": 7,
        },
        {"file": "missing.py", "start_line_base0": 0, "end_line_base0": 0, "text": "saved"},
    ]
    monkeypatch.setattr(rag, "query_language_server", lambda *args, **kwargs: {"matches": matches})

    output = StringIO()
    assert rag.semantic_grep_command(["--diff", "query"], stdout=output) == 0
    rendered = output.getvalue()
    assert rendered.count("[Indexed chunk differs from current file]") == 1
    assert "source.py:2-2\nold\n[Indexed chunk differs from current file]\n" in rendered
    assert "--- index/source.py:2-2\n+++ working tree/source.py:2-2\n" in rendered
    assert "-old\n+new\n" in rendered
    assert "tail" not in rendered
    assert "missing.py:1-1\nsaved\n[Current file unavailable]" in rendered

    output = StringIO()
    assert rag.semantic_grep_command(["query"], stdout=output) == 0
    assert "[Indexed chunk differs" not in output.getvalue()
    assert "missing.py:1-1\nsaved" in output.getvalue()
