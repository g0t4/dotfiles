from test_support import REPO_ROOT

import io
import os
import re
import subprocess
import sys

from wes_syntax_theme import syntax_theme
from pygments.token import Keyword

HIGHLIGHT = REPO_ROOT / "tools/wes_package/highlight.py"


def run_highlight(*args, input=None, env=None):
    return subprocess.run([sys.executable, str(HIGHLIGHT), *args], input=input, capture_output=True, text=True, env=env)


def test_python_and_lua_use_palette_without_bold_or_background():
    for language, source in (("py", 'def greet():\n    return "hello\\n"\n'), ("lua", 'local function greet() return "hello\\n" end\n')):
        result = run_highlight("-l", language, "--pygments", "--force-color", "-", input=source)
        assert result.returncode == 0, result.stderr
        assert "38;2;179;148;227" in result.stdout  # accepted purple keywords
        assert "38;2;217;189;131" in result.stdout  # amber escapes
        assert re.sub(r"\x1b\[[0-9;]*m", "", result.stdout) == source
        assert not re.search(r"\x1b\[(?:1m|1;|48;)", result.stdout)


def test_bash_and_sh_use_palette_for_files_and_explicit_languages(tmp_path):
    source = '#!/usr/bin/env bash\nif true; then printf "hello %s\\n" "$USER"; fi\n'
    for name in ('script.sh', 'script.bash', '.bashrc'):
        path = tmp_path / name
        path.write_text(source)
        result = run_highlight('--force-color', str(path))
        assert result.returncode == 0, result.stderr
        assert '38;2;179;148;227mif' in result.stdout  # keyword
        assert '38;2;142;203;187mprintf' in result.stdout  # builtin
        assert '38;2;172;208;149m"hello' in result.stdout  # string
        assert re.sub(r'\x1b\[[0-9;]*m', '', result.stdout) == source
        assert not re.search(r'\x1b\[(?:1m|1;|48;)', result.stdout)

    for language in ('bash', 'sh', 'shell'):
        result = run_highlight('-l', language, '--force-color', '-', input=source)
        assert result.returncode == 0, result.stderr
        assert '38;2;179;148;227mif' in result.stdout
        assert re.sub(r'\x1b\[[0-9;]*m', '', result.stdout) == source


def test_yaml_uses_palette_with_no_tools_on_path(tmp_path):
    source = 'services:\n  app:\n    image: example:latest\n    read_only: true\n'
    env = {**os.environ, 'PATH': ''}

    for name in ('compose.yaml', 'compose.yml'):
        path = tmp_path / name
        path.write_text(source)
        result = run_highlight('--pygments', '--force-color', str(path), env=env)
        assert result.returncode == 0, result.stderr
        assert '\x1b[38;2;' in result.stdout
        assert re.sub(r'\x1b\[[0-9;]*m', '', result.stdout) == source

    for language in ('yaml', 'yml'):
        result = run_highlight('--pygments', '-l', language, '--force-color', '-', input=source, env=env)
        assert result.returncode == 0, result.stderr
        assert '\x1b[38;2;' in result.stdout
        assert re.sub(r'\x1b\[[0-9;]*m', '', result.stdout) == source


def test_bash_commands_are_distinct_from_arguments_and_quoted_text():
    from pygments import lex
    from pygments.token import Name, Text
    from wes.syntax import source_lexer

    source = (
        "jq -r '.command_line // .code' trace.json | git status --short && echo done\n"
        "FOO=bar git log; 2>/dev/null jq -r '.code' trace.json\n"
        "echo 'git status'\n"
        "cat <<EOF\ngit status\nEOF\n"
    )
    tokens = list(lex(source, source_lexer('bash')))
    assert ''.join(value for _, value in tokens) == source
    assert [value for token, value in tokens if token == Name.Function] == [
        'jq', 'git', 'git', 'jq', 'cat'
    ]
    assert (Text, 'status') in tokens
    assert (Text, '--short') in tokens

    result = run_highlight('--pygments', '-l', 'sh', '--force-color', '-', input=source)
    assert result.returncode == 0, result.stderr
    assert '38;2;130;176;223mgit' in result.stdout  # external command blue
    assert '38;2;206;206;206mstatus' in result.stdout  # argument neutral


def test_redirected_file_and_no_color_stay_plain(tmp_path):
    path = tmp_path / "sample.py"
    source = 'print("hello")\n'
    path.write_text(source)
    assert run_highlight(str(path)).stdout == source
    assert run_highlight("-lpy", "-", input=source, env={**os.environ, "NO_COLOR": "1"}).stdout == source


def test_shell_previews_keep_the_palette():
    assert syntax_theme().get_style_for_token(Keyword).color.triplet == (179, 148, 227)


def test_xonsh_native_lexer_and_relative_paths(tmp_path):
    from pygments import lex
    from pygments.lexers import get_lexer_by_name
    from pygments.token import Name
    from xonsh.pyghooks import XonshLexer

    lexer = get_lexer_by_name('xonsh')
    assert isinstance(lexer, XonshLexer)
    for path in ('foo.py', './foo.py', '/tmp/foo.py'):
        source = f'value = $(cat {path})\n'
        tokens = list(lex(source, lexer))
        assert any(token == Name.Builtin and text == 'cat' for token, text in tokens)
        assert ''.join(text for _, text in tokens) == source
    marker = tmp_path / 'must-not-exist'
    sample = tmp_path / 'sample.xsh'
    sample.write_text(f'import os\n$[touch {marker}]\n')
    result = run_highlight('--force-color', str(sample))
    assert result.returncode == 0, result.stderr
    assert '\x1b[38;2;' in result.stdout
    assert not marker.exists()
    for language in ('xsh', 'xonsh'):
        result = run_highlight('--pygments', '-l', language, '--force-color', '-', input='value = $(cat foo.py)\n')
        assert result.returncode == 0, result.stderr
        assert '38;2;142;203;187mcat' in result.stdout


def test_xonsh_source_with_existing_path_without_ls_colors(tmp_path):
    target = tmp_path / 'existing.py'
    target.write_text('pass\n')
    source = f'value = $(cat {target})\n'
    env = {key: value for key, value in os.environ.items() if key != 'LS_COLORS'}

    result = run_highlight('-l', 'xonsh', '--force-color', '-', input=source, env=env)

    assert result.returncode == 0, result.stderr
    assert re.sub(r'\x1b\[[0-9;]*m', '', result.stdout) == source


def test_xonsh_python_tokens_match_python_after_imports():
    from pygments import lex
    from wes.syntax import source_lexer

    loop = 'for i in range(5):\n    print(i)\n'
    for prefix in ('import os\n', 'import os   \n', 'from pathlib import Path\n', 'from pathlib import Path   \n', 'import os, \\\n    sys\n', 'from pathlib import (\n    Path,\n)\n'):
        tokens = list(lex(prefix + loop, source_lexer('xonsh')))
        # Compare just the loop, retaining token types and whitespace exactly.
        offset = 0
        actual = []
        for token, value in tokens:
            if offset >= len(prefix):
                actual.append((token, value))
            offset += len(value)
        assert actual == list(lex(loop, source_lexer('python'))), prefix


def test_diff_tokens_use_palette_and_preserve_context():
    from rich.console import Console
    from wes.syntax import load_palette, syntax

    source = 'diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-old\n+new\n context\n'
    stream = io.StringIO()
    Console(file=stream, force_terminal=True, color_system='truecolor', no_color=False, width=100).print(syntax(source, 'diff'))
    ansi = stream.getvalue()
    colors = load_palette()
    for role, line in (
        ('diff_add', '+new'),
        ('diff_delete', '-old'),
        ('diff_header', 'diff --git'),
        ('diff_hunk', '@@'),
    ):
        rgb = ';'.join(map(str, bytes.fromhex(colors[role][1:])))
        assert re.search(rf'\x1b\[38;2;{rgb}(?:;49)?m{re.escape(line)}', ansi)
    assert not re.search(r'\x1b\[(?:1m|1;|3m|3;|48;)', ansi)
    assert ' context' in re.sub(r'\x1b\[[0-9;]*m', '', ansi)
