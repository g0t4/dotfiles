import io

import pytest

from plain import main, strip_ansi


def test_strips_sgr_sequence():
    assert strip_ansi("\x1b[1;38;5;180mGPU\x1b[0m") == "GPU"


def test_strips_cursor_move():
    assert strip_ansi("\x1b[2K\x1b[10;1Hfoo") == "foo"


def test_strips_osc_title():
    assert strip_ansi("\x1b]0;window title\x07after") == "after"


def test_strips_osc_hyperlink_with_st_terminator():
    assert strip_ansi("\x1b]8;;http://example.com\x1b\\link\x1b]8;;\x1b\\") == "link"


def test_strips_stray_two_byte_sequence():
    assert strip_ansi("\x1b(Bfoo") == "foo"


def test_strips_device_attribute_mode():
    assert strip_ansi("\x1b[?25l\x1b[?1049lfoo") == "foo"


def test_default_keeps_trailing_whitespace():
    assert strip_ansi("\x1b[0mhello  \n") == "hello  \n"


def test_strip_all_strips_controls_and_trailing_whitespace():
    assert strip_ansi("\x1b[0mhello  \x00\n", strip_all=True) == "hello\n"


def test_main_reads_stdin():
    out = io.StringIO()
    rc = main([], stdin=io.StringIO("\x1b[31mred\x1b[0m\n"), stdout=out)
    assert rc == 0
    assert out.getvalue() == "red\n"


def test_main_reads_file(tmp_path):
    target = tmp_path / "in.txt"
    target.write_text("\x1b[1mbold\x1b[0m\n")
    out = io.StringIO()
    rc = main([str(target)], stdout=out)
    assert rc == 0
    assert out.getvalue() == "bold\n"


def test_main_reports_missing_file():
    out = io.StringIO()
    rc = main(["/nonexistent/does-not-exist.txt"], stdout=out)
    assert rc == 1


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert "plain 0.1.0" in capsys.readouterr().out
