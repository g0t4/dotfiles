from types import SimpleNamespace

import pytest
from prompt_toolkit.document import Document

import clanker_retrieval as rag
from clanker_attachments import expand_attachments
from clanker_completion import ClankerReplCompleter


def test_prompt_and_cli_share_server_and_switch_roots(tmp_path, monkeypatch):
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
    candidates = ClankerReplCompleter(tmp_path).get_completions(Document("Please /ra"), None)
    assert "/rag" in {candidate.text for candidate in candidates}

    expanded = expand_attachments("/rag Where is the entry point? /rag")
    assert expanded.startswith("Where is the entry point?\n\n")
    assert expanded.endswith("result.py:1-3\nrelevant code")
    assert len(servers[0].requests) == 1
    assert [request["query"] for request in servers[0].requests] == [
        "Where is the entry point?",
    ]
    assert [request["trace_source"] for request in servers[0].requests] == [
        "clanker-rag",
    ]
    assert all(request["domains"] == "GLOBAL" for request in servers[0].requests)

    monkeypatch.chdir(roots[1])
    assert rag.semantic_grep_command(["CLI", "Find dispatch", "--domain", "py"]) == 0
    assert servers[0].closed
    assert servers[1].root == roots[1]
    [request] = servers[1].requests
    assert request["vimFiletype"] == "py"
    assert request["instruct"] == "Find dispatch"
    assert request["trace_source"] == "semantic-grep-cli"
    assert "domains" not in request


def test_slop_grep_argv_scoping_and_smuggling_guards(tmp_path):
    # Default scope: prefer-root with fallback handled by the CLI.
    assert rag.slop_grep_argv("find dispatch", 5, prefer_root=tmp_path) == [
        "--json", "--limit", "5", "--prefer-root", str(tmp_path), "--", "find dispatch",
    ]
    # root="global" skips the root filter entirely.
    assert rag.slop_grep_argv("find dispatch", 5, root="global") == [
        "--json", "--limit", "5", "--", "find dispatch",
    ]
    # Options come only from validated parameters, before "--".
    assert rag.slop_grep_argv("blue square", 3, options=("/video", "/domain:py"),
                              root="global") == [
        "--json", "--limit", "3", "--", "/video", "/domain:py", "blue square",
    ]
    # traces selects the separate collection before "--".
    assert rag.slop_grep_argv("context overflow", 2, traces=True, root="global") == [
        "--json", "--traces", "--limit", "2", "--", "context overflow",
    ]
    # Explicit aliases become /root:ALIAS after --, resolved by the CLI.
    assert rag.slop_grep_argv("badge", 3, root="m2", options=("/video",)) == [
        "--json", "--limit", "3", "--", "/root:m2", "/video", "badge",
    ]
    # Queries starting with / or - cannot smuggle options or flags.
    for bad in ("/traces leak", "--json query", "-l query"):
        with pytest.raises(rag.RetrievalError):
            rag.slop_grep_argv(bad, 5, root="global")
    # Interior slash words are plain text, not parsed options.
    assert rag.slop_grep_argv("video /traces query", 5, root="global")[-1] == "video /traces query"
    with pytest.raises(rag.RetrievalError):
        rag.slop_grep_argv("query", 0, root="global")
    with pytest.raises(rag.RetrievalError):
        rag.slop_grep_argv("query", rag.SLOP_GREP_MAX_LIMIT + 1, root="global")
    with pytest.raises(rag.RetrievalError):
        rag.slop_grep_argv("query", 5, root="/tmp/escape")
    with pytest.raises(rag.RetrievalError):
        rag.slop_grep_argv("", 5)


def test_slop_grep_tool_options_and_root_preference(monkeypatch, tmp_path):
    import json

    calls = []

    class Completed:
        returncode = 0
        stdout = json.dumps([{
            "root": "/somewhere", "path": "clip.mp4", "start": 10.0, "end": 20.0,
            "text": "   a   notification   badge  \nmore ", "score": 0.62,
            "model": "jina", "modality": "video",
        }])
        stderr = ""

    monkeypatch.setattr(rag.subprocess, "run", lambda argv, **kw: (calls.append(argv), Completed())[1])
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").touch()
    tool = rag.make_slop_grep_tool()

    out = tool.invoke({"query": "badge", "kind": "video"})
    assert calls[-1][1:] == [
        "--json", "--limit", "5", "--prefer-root", str(tmp_path), "--", "/video", "badge"
    ]
    assert "/somewhere/clip.mp4 @10.0-20.0s [jina/video 0.620]" in out
    assert "a   notification   badge  \nmore" in out
    tool.invoke({"query": "dispatch", "kind": "text", "model": "qwen",
                 "reranker": "jina", "domain": "py"})
    assert calls[-1][-6:] == ["--", "/qwen", "/rj", "/text", "/domain:py", "dispatch"]

    # root="global" skips the root filter; paths and unsafe aliases are refused.
    tool.invoke({"query": "badge", "root": "global"})
    assert "--prefer-root" not in calls[-1][1:]
    assert not any(arg.startswith("/root:") for arg in calls[-1])
    tool.invoke({"query": "badge", "root": "m2"})
    assert "/root:m2" in calls[-1][1:]
    assert "alias" in tool.invoke({"query": "badge", "root": "/etc"})
    assert "alias" in tool.invoke({"query": "badge", "root": "a/b"})

    # traces are only searched with explicit opt-in.
    tool.invoke({"query": "badge"})
    assert "--traces" not in calls[-1][1:]
    tool.invoke({"query": "badge", "traces": True})
    assert "--traces" in calls[-1][1:] and calls[-1][1:].index("--traces") < calls[-1][1:].index("--")

    # The query cannot smuggle options.
    assert "plain text" in tool.invoke({"query": "/traces badge"})
    assert "plain text" in tool.invoke({"query": "--json badge"})


def test_slop_grep_reports_clear_failures(monkeypatch):
    import subprocess

    tool = rag.make_slop_grep_tool()
    monkeypatch.setattr(rag.subprocess, "run",
                        lambda *a, **kw: (_ for _ in ()).throw(
                            subprocess.TimeoutExpired(cmd="slop_grep", timeout=1)))
    assert "timed out" in tool.invoke({"query": "q"})

    class Completed:
        returncode = 1
        stdout = ""
        stderr = "Unknown search root: nope"

    monkeypatch.setattr(rag.subprocess, "run", lambda *a, **kw: Completed())
    assert "slop_grep failed: Unknown search root: nope" in tool.invoke({"query": "q"})

    def missing(*a, **kw):
        raise FileNotFoundError()

    monkeypatch.setattr(rag.subprocess, "run", missing)
    assert "not installed" in tool.invoke({"query": "q"})

    class BadJson:
        returncode = 0
        stdout = "not json"
        stderr = ""

    monkeypatch.setattr(rag.subprocess, "run", lambda *a, **kw: BadJson())
    assert "invalid JSON" in tool.invoke({"query": "q"})


def test_rag_without_index_continues_prompt(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    errors = []
    assert expand_attachments("/rag Explain this", on_error=errors.append) == "Explain this"
    assert errors == ["/rag unavailable: The current Git repo needs a .rag index"]


def test_turn_exposes_slop_grep_tool_to_model_everywhere(shell, tmp_path, monkeypatch):
    import json

    from langchain_core.messages import AIMessage

    from clanker_mode import run_agent

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").touch()
    (tmp_path / ".rag").mkdir()
    calls = []

    class Completed:
        def __init__(self, rows):
            self.returncode = 0
            self.stdout = json.dumps(rows)
            self.stderr = ""

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return Completed([{
            "root": str(tmp_path), "path": "result.py", "line": 3, "end_line": 3,
            "text": "def dispatch(): ...", "score": 0.71, "model": "jina",
        }])

    monkeypatch.setattr(rag.subprocess, "run", fake_run)

    class Model:
        def bind_tools(self, tools):
            assert any(tool["function"]["name"] == "slop_grep" for tool in tools)
            assert not any(tool["function"]["name"] == "semantic_grep" for tool in tools)
            return self

        def invoke(self, messages):
            if messages[-1].type == "human":
                return AIMessage(content="", tool_calls=[{
                    "id": "search",
                    "name": "slop_grep",
                    "args": {"query": "find dispatch"},
                }])
            content = messages[-1].content
            assert f"{tmp_path}/result.py:3 [jina 0.710]" in content
            assert "def dispatch(): ..." in content
            return AIMessage(content="Found dispatch.")

    # Works in a Git repo (prefer-root scoped) and outside one (no scope).
    assert run_agent("Find the entry point", shell, model=Model(), trace_dir=tmp_path) == "Found dispatch."
    argv = calls[0][1:]
    assert argv[:3] == ["--json", "--limit", "5"]
    assert argv[3:] == ["--prefer-root", str(tmp_path), "--", "find dispatch"]

    import os
    monkeypatch.chdir(os.sep)
    assert run_agent("again", shell, model=Model(), trace_dir=tmp_path) == "Found dispatch."
    assert "--prefer-root" not in calls[1][1:]
    assert calls[1][1:][-1] == "find dispatch"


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


def test_slop_grep_preserves_code_and_reports_both_scores():
    row = {"root": "/repo", "path": "test.py", "line": 1, "end_line": 2, "model": "qwen",
               "score": 0.55, "reranker": "jina", "rerank_score": 0.89, "text": "if x:\n    return x"}
    result = rag.format_slop_grep_rows([row])
    assert result == "/repo/test.py:1-2 [qwen 0.550 → jina 0.890]\nif x:\n    return x"
    assert len(rag.format_slop_grep_rows([row] * 3, max_total=2 * len(result))) <= 2 * len(result)


def test_screens_routes_without_repo(monkeypatch, capsys):
    def run(argv, **kwargs):
        assert argv == [str(rag.SLOP_GREP_BIN), "--screens", "go", "touch", "grass"]
        return SimpleNamespace(stdout="one.png\n", stderr="", returncode=0)

    monkeypatch.setattr(rag.subprocess, "run", run)
    assert rag.semantic_grep_command(["--screens", "go", "touch", "grass"]) == 0
    assert capsys.readouterr().out == "one.png\n"
