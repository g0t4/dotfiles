import json
import pytest

from json_query import (
    JsonQueryError,
    complete_full,
    evaluate,
    main,
    query,
    resolve_path,
    _load_json_text,
)


DOC = {
    "name": "dotfiles",
    "version": "0.1.0",
    "scripts": {"colorcode": "x", "pstree_grep": "y"},
    "deps": {"rich": "1.0", "xonsh": "2.0"},
    "users": [{"name": "alice"}, {"name": "bob"}],
    "tags": ["a", "b", "a"],
}
TEXT = json.dumps(DOC)


def test_line_comments_stripped():
    commented = """
    {
      // a line comment
      "name": "dotfiles",
      /* a block comment */
      "version": "0.1.0"
    }
    """
    data = _load_json_text(commented)
    assert data == {"name": "dotfiles", "version": "0.1.0"}


def test_comments_inside_strings_preserved():
    commented = '{"url": "http://example.com", "path": "a/*b*/c"}'
    data = _load_json_text(commented)
    assert data == {"url": "http://example.com", "path": "a/*b*/c"}


def test_query_handles_commented_file():
    commented = '{\n  // comment\n  "scripts": {"x": "y"}\n}'
    assert query(commented, ".scripts") == ['{\n  "x": "y"\n}']


def test_trailing_comma_removed():
    commented = '{\n  "scripts": {"x": "y",},\n  "tags": ["a", "b",],\n}'
    assert query(commented, ".scripts") == ['{\n  "x": "y"\n}']


def test_trailing_comma_with_comment_between():
    # A trailing comma followed by a comment (not just whitespace) before the
    # closing bracket must still be stripped. Comments are removed first.
    commented = (
        '{\n'
        '  "agent": {\n'
        '    "model": "x",\n'
        '    // commented-out extra\n'
        '    // fields\n'
        '  },\n'
        '  "vim": true\n'
        '}'
    )
    assert query(commented, ".agent | keys") == ['[\n  "model"\n]']


def test_scalar_name():
    assert query(TEXT, ".name") == ['"dotfiles"']


def test_bare_key_name_is_root_dotted():
    assert query(TEXT, "name") == ['"dotfiles"']


def test_root_returns_indented_document():
    lines = query(TEXT, ".")
    assert len(lines) == 1
    rendered = lines[0]
    assert rendered.startswith("{")
    assert "  \"name\": \"dotfiles\"" in rendered


def test_array_index():
    assert query(TEXT, ".users[0].name") == ['"alice"']


def test_array_iteration_pipe():
    assert query(TEXT, ".users[] | .name") == ['"alice"', '"bob"']


def test_array_iteration_direct():
    assert query(TEXT, ".users[].name") == ['"alice"', '"bob"']


def test_array_iteration_middle_pipe():
    assert query(TEXT, ".users | .[] | .name") == ['"alice"', '"bob"']


def test_keys_operation_on_table():
    assert query(TEXT, ".scripts keys") == [
        '[\n  "colorcode",\n  "pstree_grep"\n]'
    ]


def test_keys_on_root():
    assert query(TEXT, "keys") == [
        '[\n  "deps",\n  "name",\n  "scripts",\n  "tags",\n  "users",\n  "version"\n]'
    ]


def test_keys_after_pipe():
    assert query(TEXT, ".deps | keys") == [
        '[\n  "rich",\n  "xonsh"\n]'
    ]


def test_length_and_type():
    assert query(TEXT, ".deps | length") == ["2"]
    assert query(TEXT, ".deps | type") == ['"object"']


def test_unique_and_sort_on_array():
    assert query(TEXT, ".tags | unique") == [
        '[\n  "a",\n  "b"\n]'
    ]
    assert query(TEXT, ".tags | sort") == [
        '[\n  "a",\n  "a",\n  "b"\n]'
    ]


def test_comma_splits_into_two_streams():
    assert query(TEXT, ".scripts | keys, .deps | keys") == [
        '[\n  "colorcode",\n  "pstree_grep"\n]',
        '[\n  "rich",\n  "xonsh"\n]',
    ]


def test_slice():
    assert query(TEXT, ".users[1:].name") == ['"bob"']


def test_to_entries_and_back():
    entries = query(TEXT, ".deps | to_entries")
    assert len(entries) == 1
    assert '"key": "rich"' in entries[0]
    assert '"value": "1.0"' in entries[0]
    assert query(TEXT, ".deps | to_entries | from_entries") == [
        '{\n  "rich": "1.0",\n  "xonsh": "2.0"\n}'
    ]


def test_compact_mode_single_line():
    assert query(TEXT, ".users", compact=True) == [
        '[ { "name": "alice" }, { "name": "bob" } ]'
    ]


def test_raw_mode_unquotes_strings():
    assert query(TEXT, ".users[0].name", raw=True) == ["alice"]


def test_raw_mode_keeps_strings_in_nested_objects():
    # ``-r`` only unquotes top-level string scalars; strings inside an
    # object/array stay JSON-quoted.
    lines = query(TEXT, ".users", compact=True, raw=True)
    assert lines == ['[ { "name": "alice" }, { "name": "bob" } ]']


def test_select_equality_filters_stream():
    assert query(TEXT, '.users[] | select(.name == "alice") | .name') == [
        '"alice"'
    ]


def test_select_comparison_and_logic():
    assert query(TEXT, '.users[] | select(.name != "bob") | .name') == ['"alice"']
    assert query(TEXT, '.users[] | select(.name == "alice" or .name == "bob") | .name') == [
        '"alice"',
        '"bob"',
    ]


def test_select_filters_nothing_when_condition_false():
    assert query(TEXT, '.users[] | select(.name == "zoe") | .name') == []


def test_scalar_iteration_raises():
    with pytest.raises(JsonQueryError):
        query(TEXT, ".name[]")


def test_missing_key_raises():
    with pytest.raises(JsonQueryError):
        query(TEXT, ".nope")


def test_index_out_of_range_raises():
    with pytest.raises(JsonQueryError):
        query(TEXT, ".users[9]")


def test_evaluate_returns_parsed_values():
    assert evaluate(DOC, ".users[] | .name") == ["alice", "bob"]


def test_complete_full_non_pipe():
    candidates = complete_full(DOC, ".scr")
    assert candidates == [".scripts"]


def test_complete_full_root_keys():
    candidates = complete_full(DOC, ".")
    assert set(candidates) == {
        ".name",
        ".version",
        ".scripts",
        ".deps",
        ".users",
        ".tags",
    }

    candidates = complete_full(DOC, "")
    assert "keys" in candidates
    assert "length" in candidates


def test_complete_full_pipe_offers_path_and_operators():
    candidates = complete_full(DOC, ".scripts | ")
    assert ".scripts | .colorcode" in candidates
    assert ".scripts | keys" in candidates


def test_complete_full_bracket():
    candidates = complete_full(DOC, '.scripts["colo')
    assert '.scripts["colorcode"]' in candidates


def test_complete_full_array_index():
    candidates = complete_full(DOC, ".users[")
    assert ".users[0]" in candidates
    assert ".users[]" in candidates


def test_complete_full_partial_pipe_does_not_crash():
    # The discovered/fallback document may not contain the key being probed;
    # the completer must not raise while trying to evaluate a partial path.
    candidates = complete_full({"no": "users"}, ".users[] | ")
    # Operators are still offered (with the pipe base re-emitted) even though
    # ``users`` is missing.
    assert ".users[] | keys" in candidates
    assert ".users[] | length" in candidates


def test_complete_full_missing_key_partial_degrades():
    candidates = complete_full(DOC, ".nope | .")
    # A missing key yields no object-key candidates but does not crash.
    assert isinstance(candidates, list)


def test_main_file_second_writes_rendered(tmp_path):
    file = tmp_path / "demo.json"
    file.write_text(TEXT)
    lines = _run_main([".name", str(file)])
    assert lines == ['"dotfiles"']


def test_main_file_first_flipped(tmp_path):
    file = tmp_path / "demo.json"
    file.write_text(TEXT)
    lines = _run_main([str(file), ".name"])
    assert lines == ['"dotfiles"']


def test_main_reads_stdin_when_no_file():
    lines = _run_main_with_stdin([".users[] | .name"], TEXT)
    assert lines == ['"alice"', '"bob"']


def test_main_bad_json_returns_nonzero(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{ not json")
    assert main([".name", str(bad)]) == 1


def test_main_missing_key_returns_nonzero(tmp_path):
    file = tmp_path / "demo.json"
    file.write_text(TEXT)
    assert main([".nope", str(file)]) == 1


def test_main_no_args_shows_help():
    assert main([]) == 0


def _run_main(argv):
    import io
    from contextlib import redirect_stdout

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main(argv)
    assert code == 0
    return buffer.getvalue().splitlines()


def _run_main_with_stdin(argv, stdin_text):
    import io
    from contextlib import redirect_stdout

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main(argv, stdin=io.StringIO(stdin_text))
    assert code == 0
    return buffer.getvalue().splitlines()
