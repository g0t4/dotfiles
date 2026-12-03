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
    assert all(request["domains"] == "GLOBAL" for request in servers[0].requests)
    assert servers[0].requests[1]["instruct"] == "Find the CLI"

    monkeypatch.chdir(roots[1])
    assert rag.semantic_grep_command(["CLI", "Find dispatch", "--domain", "py"]) == 0
    assert servers[0].closed
    assert servers[1].root == roots[1]
    [request] = servers[1].requests
    assert request["vimFiletype"] == "py"
    assert request["instruct"] == "Find dispatch"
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

    def retrieve(root, query, instruct):
        queries.append((root, query, instruct))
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
    assert queries == [(tmp_path, "find dispatch", rag.DEFAULT_INSTRUCTION)]
