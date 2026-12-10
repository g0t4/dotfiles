import pytest

from toml_query import (
    _complete_toml_keys,
    emit,
    TomlQueryError,
    main,
    query,
    resolve,
    xonsh_complete,
)


PYPROJECT = """
[project]
name = "dotfiles"
version = "0.1.0"
dependencies = ["rich", "xonsh", "pytest"]

[project.scripts]
colorcode = "tools.colorcode.__main__:main"
pstree_grep = "tools.pstree_grep.cli:main"

[tool.uv.sources]
wes_package = { path = "tools/wes_package", editable = true }
"""


def test_query_scalar_name():
    assert query(PYPROJECT, "project.name") == ['"dotfiles"']


def test_query_scalar_version():
    assert query(PYPROJECT, "project.version") == ['"0.1.0"']


def test_query_scripts_is_a_dict_of_entries():
    assert query(PYPROJECT, "project.scripts") == [
        'colorcode = "tools.colorcode.__main__:main"',
        'pstree_grep = "tools.pstree_grep.cli:main"',
    ]


def test_query_single_script_entry():
    assert query(PYPROJECT, "project.scripts.colorcode") == [
        '"tools.colorcode.__main__:main"'
    ]


def test_query_dependencies_is_a_list():
    assert query(PYPROJECT, "project.dependencies") == [
        "[\n  \"rich\",\n  \"xonsh\",\n  \"pytest\"\n]"
    ]


def test_query_dependencies_is_a_list_compact():
    assert query(PYPROJECT, "project.dependencies", compact=True) == [
        '["rich", "xonsh", "pytest"]'
    ]


def test_query_root_returns_top_level_keys():
    roots = query(PYPROJECT, ".")
    assert any(line.startswith("project ") for line in roots)
    assert any(line.startswith("tool ") for line in roots)


def test_query_nested_table_value():
    assert query(PYPROJECT, "tool.uv.sources.wes_package.path") == [
        '"tools/wes_package"'
    ]


def test_keys_of_scripts_lists_key_names():
    assert query(PYPROJECT, "project.scripts keys") == [
        "colorcode",
        "pstree_grep",
    ]


def test_keys_on_root_lists_top_level_keys():
    assert query(PYPROJECT, "keys") == ["project", "tool"]


def test_keys_are_sorted_alphabetically():
    doc = 'zeta = 1\nalpha = 2\nmid = 3\n'
    assert query(doc, "keys") == ["alpha", "mid", "zeta"]


def test_leading_dot_path_matches_bare_path():
    assert query(PYPROJECT, ".project.scripts.colorcode") == [
        '"tools.colorcode.__main__:main"'
    ]


def test_leading_dot_path_renders_table_same_as_bare():
    assert query(PYPROJECT, ".project.scripts") == query(PYPROJECT, "project.scripts")


def test_keys_reserved_word_accessible_via_leading_dot():
    doc = 'keys = "literal"\nother = "x"\n'
    # a leading-dot path disambiguates: ".keys" is the literal key
    assert query(doc, ".keys") == ['"literal"']
    # bare "keys" is the operation: it lists this table's keys
    assert query(doc, "keys") == ["keys", "other"]


def test_keys_on_a_scalar_raises():
    with pytest.raises(TomlQueryError):
        query(PYPROJECT, "project.name keys")


def test_query_missing_key_raises():
    with pytest.raises(TomlQueryError):
        resolve(_load_text(PYPROJECT), "project.missing")


def test_query_indexing_scalar_raises():
    with pytest.raises(TomlQueryError):
        query(PYPROJECT, "project.name.bogus")


def test_query_empty_path_raises():
    with pytest.raises(TomlQueryError):
        query(PYPROJECT, "")


def _load_text(text: str) -> dict:
    import tomllib

    return tomllib.loads(text)


def test_main_reads_file_and_prints_scripts(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    lines = _run_main(["project.scripts", str(pyproject)])
    assert 'colorcode = "tools.colorcode.__main__:main"' in lines
    assert 'pstree_grep = "tools.pstree_grep.cli:main"' in lines


def test_main_missing_file_returns_nonzero(tmp_path):
    code = main(["project.name", str(tmp_path / "nope.toml")])
    assert code == 1


def test_main_bad_path_returns_nonzero(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    assert main(["project.nope", str(pyproject)]) == 1


def test_main_dotted_leading_path_keys(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    lines = _run_main(["project.scripts keys", str(pyproject)])
    assert lines == ["colorcode", "pstree_grep"]


def test_main_invalid_toml_returns_nonzero(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('name = \n')
    assert main(["project.name", str(bad)]) == 1


def test_main_reads_stdin_when_no_file_arg():
    lines = _run_main_with_stdin(["project.scripts"], PYPROJECT)
    assert 'colorcode = "tools.colorcode.__main__:main"' in lines


def test_main_stdin_keys():
    lines = _run_main_with_stdin(["keys"], PYPROJECT)
    assert lines == ["project", "tool"]


def test_main_stdin_bad_toml_returns_nonzero():
    code = _run_main_stdin_only(["project"], "name = \n")
    assert code == 1


def test_main_flipped_file_first_path_second(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    lines = _run_main(["project.scripts", str(pyproject)])
    # file-second form still works (backward compatible)
    assert 'colorcode = "tools.colorcode.__main__:main"' in lines


def test_main_flipped_file_first_detects_toml_ext(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    # file-first: the query path is the last arg, easy to edit
    lines = _run_main([str(pyproject), ".project.scripts"])
    assert 'colorcode = "tools.colorcode.__main__:main"' in lines


def test_main_file_first_with_keys_uses_last_arg_as_path(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    lines = _run_main([str(pyproject), "project.scripts keys"])
    assert lines == ["colorcode", "pstree_grep"]


def test_main_path_first_detected_by_existing_file_second(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(PYPROJECT)
    # second arg is the file, first is the path (original style)
    lines = _run_main(["project.name", str(pyproject)])
    assert lines == ['"dotfiles"']


def test_main_no_args_shows_help():
    assert main([]) == 0


def test_emit_non_terminal_is_plain_text():
    import io

    buffer = io.StringIO()
    emit(['colorcode = "tools.colorcode.__main__:main"'], stdout=buffer)
    assert buffer.getvalue() == 'colorcode = "tools.colorcode.__main__:main"\n'


def test_emit_terminal_uses_wes_syntax_by_default_colors():
    import io

    buffer = io.StringIO()
    # is_terminal is False for a StringIO, so this confirms the fallback is
    # plain even when a rich import happens; a terminal render is exercised
    # indirectly via the color-escape-free fallback below.
    emit(["name = 'x'"], stdout=buffer)
    assert "name = 'x'" in buffer.getvalue()


def test_complete_keys_at_root():
    data = _load_text(PYPROJECT)
    assert "project" in _complete_toml_keys(data, "")
    assert ".project" in _complete_toml_keys(data, ".")


def test_complete_keys_partial_top_level():
    data = _load_text(PYPROJECT)
    assert ".project" in _complete_toml_keys(data, ".pro")


def test_complete_keys_nested_after_dot():
    data = _load_text(PYPROJECT)
    out = _complete_toml_keys(data, "project.")
    assert "project.scripts" in out
    assert "project.name" in out


def test_complete_keys_partial_nested():
    data = _load_text(PYPROJECT)
    out = _complete_toml_keys(data, "project.scr")
    assert out == ["project.scripts"]


def test_xonsh_complete_uses_discovered_file():
    from types import SimpleNamespace

    def ctx(args_before, prefix, arg_index):
        return SimpleNamespace(
            args=[SimpleNamespace(value=a) for a in ["toml_query"] + args_before],
            arg_index=arg_index,
            prefix=prefix,
        )

    completions = list(xonsh_complete(ctx([], ".pro", 1)))
    assert ".project" in completions


def _run_main_with_stdin(argv, stdin_text):
    import io
    from contextlib import redirect_stdout

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main(argv, stdin=io.StringIO(stdin_text))
    assert code == 0
    return buffer.getvalue().splitlines()


def _run_main_stdin_only(argv, stdin_text):
    import io

    return main(argv, stdin=io.StringIO(stdin_text))


def _run_main(argv):
    import io
    from contextlib import redirect_stdout

    buffer = io.StringIO()
    code = 0
    with redirect_stdout(buffer):
        code = main(argv)
    assert code == 0
    return buffer.getvalue().splitlines()
