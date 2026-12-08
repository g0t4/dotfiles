"""Shell command launches once, detaches stdio, and preserves literal arguments."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import patch

from launch import decode_open, main

launcher = Path(__file__).with_name('pip-rot').resolve()
with tempfile.TemporaryDirectory() as directory:
    home = Path(directory)
    executable = home / 'Applications/Pip Rot.app/Contents/MacOS/Pip Rot'
    executable.parent.mkdir(parents=True)
    executable.write_text('''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
with (Path.home() / 'calls').open('a') as stream:
    stream.write(json.dumps(sys.argv[1:]) + '\\n')
time.sleep(1)
''')
    executable.chmod(0o755)
    arguments = ['--reveal', '--', '/tmp/spaces $ " café', '/tmp/two']
    env = {**os.environ, 'HOME': str(home)}
    spaced = home / 'spaces $ " café?#%'
    spaced.mkdir()
    with patch('launch.subprocess.call', return_value=0) as open_call:
        assert main(str(executable.parents[2]), ['--reveal', str(spaced), '.']) == 0
        command, = open_call.call_args.args
        assert command[:3] == ['/usr/bin/open', '-a', str(executable.parents[2])]
        assert decode_open(command[3]) == ([str(spaced), str(Path.cwd())], True)

    # Without a bundle, the wrapper retains the detached source path.
    bin_dir = home / 'bin'
    bin_dir.mkdir()
    uv = bin_dir / 'uv'
    uv.write_text(executable.read_text().replace('sys.argv[1:]', 'sys.argv[7:]'))
    uv.chmod(0o755)
    env['PATH'] = str(bin_dir) + os.pathsep + env['PATH']
    executable.rename(executable.with_suffix('.disabled'))
    start = time.monotonic()
    result = subprocess.run([str(launcher), *arguments], env=env, capture_output=True, timeout=0.8)
    assert result.returncode == 0 and time.monotonic() - start < 0.8
    # Wait past the fake app's lifetime; a second launch would leave another row.
    time.sleep(1.3)
    assert [json.loads(line) for line in (home / 'calls').read_text().splitlines()] == [arguments]
    executable.with_suffix('.disabled').rename(executable)
    result = subprocess.run([str(launcher), '--foreground', *arguments], env=env,
                            capture_output=True, timeout=3)
    assert result.returncode == 0
    assert len((home / 'calls').read_text().splitlines()) == 2
    executable.rename(executable.with_suffix('.disabled'))
    cases = [
        (['.'], ['--', '.']),
        (['/tmp/directory with spaces'], ['--', '/tmp/directory with spaces']),
        (['--reveal', '.'], ['--reveal', '--', '.']),
        (['--', '-leading-dash'], ['--', '-leading-dash']),
        ([], ['--']),
    ]
    expected = [arguments, arguments]
    for supplied, forwarded in cases:
        result = subprocess.run([str(launcher), *supplied], env=env, capture_output=True, timeout=0.8)
        assert result.returncode == 0
        expected.append(forwarded)
        for _ in range(100):
            rows = [json.loads(line) for line in (home / 'calls').read_text().splitlines()]
            if len(rows) >= len(expected):
                break
            time.sleep(0.01)
        assert rows == expected
    time.sleep(1.1)
    assert [json.loads(line) for line in (home / 'calls').read_text().splitlines()] == expected
print('PASS: path separators, reveal, no-argument cwd, nonblocking single launch, literal arguments, foreground escape hatch')
