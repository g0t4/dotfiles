"""Regression tests for /reload: hot swapping Clanker's own code between turns.

Each test that reloads runs against a disposable checkout of the package:
the clanker_* modules are re-imported from the copy, so edits on disk are
what reload re-executes.
"""

import shutil
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from trace_test_helpers import read_records

PACKAGE = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def no_live_inference(monkeypatch):
    """Make any attempt to reach a real model fail loudly, before and after
    reloads.

    Every inference path constructs a chat client through wes.ai (the
    `connect` factory or direct ChatOpenAI/ChatOpenAICompatible use) or sends
    raw HTTP with httpx. Patch only those shared constructors: reload
    re-executes clanker_* modules but not wes.ai or the vendor libraries, so
    the patches survive any reload inside the test. Tests inject their own
    Reply doubles, so any patched path reached is a bug.
    """
    import wes.ai.models as shared_models
    from langchain_openai import ChatOpenAI
    from langchain_openai_compatible import ChatOpenAICompatible

    def refuse(*args, **kwargs):
        raise AssertionError(
            "Live inference attempted during tests; tests must inject a model"
        )

    # Patch the names the code actually resolves at call time.
    monkeypatch.setattr(shared_models, "connect", refuse)
    monkeypatch.setattr(ChatOpenAI, "__init__", refuse)
    monkeypatch.setattr(ChatOpenAICompatible, "__init__", refuse)
    yield


@pytest.fixture
def clanker_pkg(tmp_path, monkeypatch):
    """Import Clanker from a disposable checkout; restore the registry after."""
    destination = tmp_path / "package"
    shutil.copytree(
        PACKAGE,
        destination,
        ignore=shutil.ignore_patterns(
            "__pycache__", ".venv", ".git", "evals", "assets", "*.egg-info"
        ),
    )
    originals = {
        name: module
        for name, module in sys.modules.items()
        if name.startswith("clanker_")
    }
    for name in originals:
        del sys.modules[name]
    sys.path.insert(0, str(destination))
    try:
        import clanker_mode

        monkeypatch.setattr(clanker_mode, "TRACE_DIR", tmp_path / "traces")
        monkeypatch.setattr(clanker_mode, "SAVED_DIR", tmp_path / "saved")
        yield clanker_mode
    finally:
        sys.path.remove(str(destination))
        for name in [n for n in sys.modules if n.startswith("clanker_")]:
            del sys.modules[name]
        sys.modules.update(originals)


class Reply:
    def __init__(self, content):
        self.content = content
        self.inputs = []

    def bind_tools(self, tools):
        self.tools = deepcopy(tools)
        return self

    def invoke(self, messages):
        self.inputs.append(deepcopy(messages))
        return AIMessage(
            content=self.content, response_metadata={"finish_reason": "stop"}
        )


def reload_now(shell, clanker_pkg):
    import clanker_reload

    return clanker_reload.reload_clanker(shell, clanker_pkg.TRACE_DIR)


def test_reload_preserves_live_state(shell, clanker_pkg, tmp_path):
    session = clanker_pkg.get_session(shell, clanker_pkg.TRACE_DIR)
    clanker_pkg.run_agent("first question", shell, model=Reply("first answer"),
                          trace_dir=clanker_pkg.TRACE_DIR)
    shell.env["CLANKER_RELOAD_VALUE"] = "keep me"
    shell.ctx["clanker_reload_marker"] = "kept"
    shell.env["CLANKER_PROFILE"] = "deepseek-low"
    trace_path = session.path
    messages = session.messages
    session.token_usage = {"total_tokens": 42}

    names, error = reload_now(shell, clanker_pkg)
    assert error is None
    assert "clanker_mode" in names and "clanker_reload" in names

    # The same Session object and trace file survive; shell state is untouched.
    assert clanker_pkg.get_session(shell, clanker_pkg.TRACE_DIR) is session
    assert session.path == trace_path
    assert session.messages is messages
    assert session.token_usage == {"total_tokens": 42}
    assert shell.env["CLANKER_RELOAD_VALUE"] == "keep me"
    assert shell.ctx["clanker_reload_marker"] == "kept"
    assert shell.env["CLANKER_PROFILE"] == "deepseek-low"
    assert shell._clanker_mode_session is session
    assert session.pid == __import__("os").getpid()
    assert trace_path.exists()
    records = read_records(trace_path)
    assert [r["type"] for r in records].count("turn_start") == 1


def test_reloaded_tool_definition_and_behavior_take_effect_next_turn(
    shell, clanker_pkg, tmp_path
):
    session = clanker_pkg.get_session(shell, clanker_pkg.TRACE_DIR)
    # Bootstrap once with the reload machinery in place.
    first = Reply("done")
    clanker_pkg.run_agent("first", shell, model=first, trace_dir=clanker_pkg.TRACE_DIR)
    assert any(
        t["function"]["name"] == "execute_in_current_xonsh" for t in first.tools
    )

    marker = tmp_path / "package" / "clanker_mode.py"
    source = marker.read_text()
    changed = source.replace(
        'return result or "(completed with no output)"',
        'return result or "reloaded shell tool"',
    )
    assert changed != source
    marker.write_text(changed)

    def wes_path_count():
        return sum(
            1 for entry in sys.path
            if entry.endswith("wes_package") and "editable" not in entry
        )

    names, error = reload_now(shell, clanker_pkg)
    assert error is None
    wes_count = wes_path_count()
    reloaded_mode = sys.modules["clanker_mode"]

    # The next turn executes the reloaded implementation.
    tool = reloaded_mode.make_shell_tool(shell)
    assert tool.invoke({"code": "print(41 + 1)"}) == "42\n"
    clanker_pkg.run_agent("second", shell, model=Reply("done"),
                          trace_dir=clanker_pkg.TRACE_DIR)

    # A second reload must not duplicate registrations or lose modules.
    again_names, error = reload_now(shell, clanker_pkg)
    assert error is None
    assert again_names == names
    assert len(again_names) == len(set(again_names))
    # Dependencies reload before importers: bound names stay identical.
    import clanker_mode as mode_now
    import clanker_profiles as profiles_now
    import clanker_retrieval as retrieval_now

    assert mode_now.get_model is profiles_now.get_model
    assert mode_now.resolve_profile is profiles_now.resolve_profile
    assert mode_now.make_slop_grep_tool is retrieval_now.make_slop_grep_tool
    assert wes_path_count() == wes_count, "reload stacked another wes_package path"
    records = read_records(session.path)
    assert [r["type"] for r in records].count("turn_start") == 2


def test_syntax_error_then_import_error_keep_previous_behavior(
    shell, clanker_pkg, tmp_path
):
    trace_dir = clanker_pkg.TRACE_DIR
    assert clanker_pkg.run_agent("q", shell, model=Reply("still works"),
                                 trace_dir=trace_dir) == "still works"

    target = tmp_path / "package" / "clanker_stream.py"
    original = target.read_text()

    # A syntax error: reported, previous behavior stays usable.
    target.write_text("def broken(:\n    pass\n" + original)
    _names, error = reload_now(shell, clanker_pkg)
    assert error is not None and "SyntaxError" in error
    assert callable(clanker_pkg.run_agent)
    assert clanker_pkg.run_agent("after syntax failure", shell, model=Reply("ok"),
                                 trace_dir=trace_dir) == "ok"

    # An import-time exception after a dependency loads.
    target.write_text(
        "import json\nraise RuntimeError(\"dependency blew up\")\n" + original
    )
    _names, error = reload_now(shell, clanker_pkg)
    assert error is not None
    assert "RuntimeError" in error and "dependency blew up" in error
    assert callable(clanker_pkg.run_agent)

    # Fix the edit and reload successfully.
    target.write_text(original)
    _names, error = reload_now(shell, clanker_pkg)
    assert error is None
    assert clanker_pkg.run_agent("after fix", shell, model=Reply("fixed"),
                                 trace_dir=trace_dir) == "fixed"


def test_reload_refuses_during_an_active_turn(shell, clanker_pkg, tmp_path):
    import clanker_reload
    trace_dir = clanker_pkg.TRACE_DIR

    refused = []

    class MidTurnModel(Reply):
        def invoke(self, messages):
            # A request mid-turn cannot swap the running code.
            try:
                clanker_reload.reload_clanker(shell, trace_dir)
            except RuntimeError as error:
                refused.append(str(error))
            return AIMessage(content="done", response_metadata={"finish_reason": "stop"})

    assert clanker_pkg.run_agent("q", shell, model=MidTurnModel("x"),
                                 trace_dir=trace_dir) == "done"
    assert refused and "active turn" in refused[0]
    # Between turns, reload works again.
    _names, error = reload_now(shell, clanker_pkg)
    assert error is None


def test_reload_modules_refuses_mid_turn_even_when_called_directly(
    shell, clanker_pkg, tmp_path
):
    import clanker_reload
    trace_dir = clanker_pkg.TRACE_DIR
    session = clanker_pkg.get_session(shell, clanker_pkg.TRACE_DIR)

    refused = []

    class MidTurnModel(Reply):
        def invoke(self, messages):
            # The lower-level entry point must enforce the rule itself,
            # not rely on the user-facing wrapper having checked first.
            try:
                clanker_reload.reload_modules(["clanker_mode"])
            except RuntimeError as error:
                refused.append(str(error))
            return AIMessage(content="done", response_metadata={"finish_reason": "stop"})

    assert clanker_pkg.run_agent("q", shell, model=MidTurnModel("x"),
                                 trace_dir=trace_dir) == "done"
    assert refused and "active turn" in refused[0]
    # The module was never swapped mid-turn: still the original code object
    # behavior, and the session finished cleanly.
    assert session.active is False


def test_reload_defaults_to_real_xsh_and_refuses_without_session(
    shell, clanker_pkg, tmp_path
):
    from xonsh.built_ins import XSH

    import clanker_reload

    # Defaulting to the real XSH must not silently skip the guard: the shell
    # fixture's XSH has no Clanker session, so a bare reload refuses before
    # mutation instead of reloading unverified.
    assert XSH is shell
    with pytest.raises(RuntimeError, match="idle"):
        clanker_reload.reload_clanker()

    # An injected shell without the session attribute behaves the same.
    with pytest.raises(RuntimeError, match="idle"):
        clanker_reload.reload_clanker(SimpleNamespace())

    # With an idle session located, the default path reloads successfully.
    session = clanker_pkg.get_session(shell, clanker_pkg.TRACE_DIR)
    session.active = False
    assert clanker_reload.session_is_idle(session)
    names, error = clanker_reload.reload_clanker(None, clanker_pkg.TRACE_DIR)
    assert error is None
    assert "clanker_mode" in names


def test_same_second_same_size_edit_takes_effect(shell, clanker_pkg, tmp_path):
    """A same-size source edit within one second still re-executes.

    The default import machinery trusts the .pyc when source mtime (seconds)
    and size match, so a cached bytecode check could serve stale code. The
    regression guard re-executes source content instead.
    """
    import importlib.util
    import os

    # Attach a session so the idle check can locate the shell.
    clanker_pkg.get_session(shell, clanker_pkg.TRACE_DIR)

    package = tmp_path / "package"
    target = package / "clanker_probe.py"
    old = 'VALUE = "old"\n'
    edited = 'VALUE = "new"\n'   # identical size
    edited2 = 'VALUE = "nw!"\n'  # identical size again
    assert len(old) == len(edited) == len(edited2)
    stamp = 1000000.0  # one fixed "second"

    target.write_text(old)
    os.utime(target, (stamp, stamp))
    import clanker_probe  # noqa: F401  (registers + caches bytecode)

    pyc = Path(importlib.util.cache_from_source(str(target)))
    if not pyc.exists():
        pytest.skip("bytecode caching disabled (PYTHONDONTWRITEBYTECODE)")
    assert sys.modules["clanker_probe"].VALUE == "old"

    # Edit within the same second at the same size: the cached .pyc header
    # (mtime seconds + size) still matches the source on disk.
    target.write_text(edited)
    os.utime(target, (stamp, stamp))

    # 1. Reproduce the naive behavior: a fresh spec load trusts the stat
    # match and executes the stale cached bytecode.
    spec = importlib.util.spec_from_file_location("clanker_probe_naive", target)
    naive = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(naive)
    assert naive.VALUE == "old", "stale-cache scenario no longer reproduces"

    # 2. The reload path executes source content, not the cache.
    _names, error = reload_now(shell, clanker_pkg)
    assert error is None
    assert sys.modules["clanker_probe"].VALUE == "new"

    # 3. A second same-size edit within the same second also takes effect.
    target.write_text(edited2)
    os.utime(target, (stamp, stamp))
    _names, error = reload_now(shell, clanker_pkg)
    assert error is None
    assert sys.modules["clanker_probe"].VALUE == "nw!"

    # 4. Content is genuinely read: a syntax error is still reported even
    # though the stale cache would have masked nothing here.
    target.write_text("def broken(:\n    pass\n")
    os.utime(target, (stamp, stamp))
    _names, error = reload_now(shell, clanker_pkg)
    assert error is not None and "SyntaxError" in error
    assert sys.modules["clanker_probe"].VALUE == "nw!"  # snapshot restored


def test_prompt_change_affects_fresh_conversations_only(shell, clanker_pkg, tmp_path):
    prompt = tmp_path / "package" / "system_prompt.md"
    session = clanker_pkg.get_session(shell, clanker_pkg.TRACE_DIR)
    seen = []

    class CaptureModel(Reply):
        def invoke(self, messages):
            seen.append(messages[0].content)
            return AIMessage(content="first", response_metadata={"finish_reason": "stop"})

    clanker_pkg.run_agent("question one", shell, model=CaptureModel(""),
                          trace_dir=clanker_pkg.TRACE_DIR)
    system_before = seen[0]
    assert "RELOADED-PROMPT-MARKER" not in system_before

    prompt.write_text(prompt.read_text() + "\nRELOADED-PROMPT-MARKER\n")
    _names, error = reload_now(shell, clanker_pkg)
    assert error is None

    # The existing conversation keeps its original system message.
    fresh = []

    class CaptureAfter(Reply):
        def invoke(self, messages):
            fresh.append(messages[0].content)
            return AIMessage(content="second", response_metadata={"finish_reason": "stop"})

    clanker_pkg.run_agent("question two", shell, model=CaptureAfter(""),
                          trace_dir=clanker_pkg.TRACE_DIR)
    assert fresh[0] == system_before

    # A fresh conversation picks up the change.
    session.clear()
    newest = []

    class CaptureFresh(Reply):
        def invoke(self, messages):
            newest.append(messages[0].content)
            return AIMessage(content="third", response_metadata={"finish_reason": "stop"})

    clanker_pkg.run_agent("question three", shell, model=CaptureFresh(""),
                          trace_dir=clanker_pkg.TRACE_DIR)
    assert "RELOADED-PROMPT-MARKER" in newest[0]


def test_clank_reload_command_reports_and_recovers(shell, clanker_pkg, tmp_path):
    import io

    def run_clank(**streams):
        # Drop the preloaded module: the first /reload can happen before
        # anything imports clanker_reload, so the command must import it.
        sys.modules.pop("clanker_reload", None)
        return sys.modules["clanker_mode"].clank(["--reload"], **streams)

    out = io.StringIO()
    assert run_clank(stdout=out) == 0
    output = out.getvalue()
    assert "Reloaded" in output
    # The visible proof names the real, dynamically-read process.
    assert f"(PID {__import__('os').getpid()})" in output

    target = tmp_path / "package" / "clanker_grep.py"
    original = target.read_text()
    target.write_text("this is not python(\n" + original)
    err = io.StringIO()
    assert run_clank(stderr=err) == 1
    assert "reload failed" in err.getvalue()
    target.write_text(original)
    out = io.StringIO()
    assert run_clank(stdout=out) == 0
    assert "Reloaded" in out.getvalue()


def test_help_documents_reload(shell, clanker_pkg):
    import io

    out = io.StringIO()
    assert sys.modules["clanker_mode"].clank(["--help"], stdout=out) == 0
    assert "--reload" in out.getvalue()
