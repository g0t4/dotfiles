"""Exercise only the trash wrapper; no real files enter Trash."""
import json
import os
from pathlib import Path
import shutil
import subprocess


def test_macos_trash_pins_finder_mode_and_passes_arguments(tmp_path):
    source = Path(__file__).with_name('packages-hardware-specific.fish').read_text()
    wrapper = source[source.index('function trash\n'):source.index('\n# mostly for fun')]
    assert 'command /opt/homebrew/bin/trash -F $argv' in wrapper
    fake = tmp_path / 'fake-trash'
    log = tmp_path / 'calls.json'
    fake.write_text('#!/usr/bin/env python3\nimport json,os,sys\nopen(os.environ["TRASH_TEST_LOG"], "w").write(json.dumps(sys.argv[1:]))\n')
    fake.chmod(0o755)
    isolated = tmp_path / 'wrapper.fish'
    isolated.write_text('set -g IS_MACOS true\n' + wrapper.replace('/opt/homebrew/bin/trash', str(fake)))
    fish = shutil.which('fish')
    args = ['file with spaces', 'quote " café', '-lv']
    result = subprocess.run([fish, '-c', f'source {isolated}; trash $argv', '--', *args],
                            env={**os.environ, 'TRASH_TEST_LOG': str(log)}, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(log.read_text()) == ['-F', *args]
    fake.unlink()
    result = subprocess.run([fish, '-c', f'source {isolated}; trash $argv', '--', 'file'],
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert 'Homebrew trash missing' in result.stderr
