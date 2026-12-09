"""Guard against the None-status crash in the wes prompt.

When a command is interrupted (ctrl-c) before it completes, xonsh fires
``on_postcommand`` with ``rtn=None`` (it comes from ``history.last_cmd_rtn``,
which is unset for a command that never finished).  ``_prompt_pipeline_status``
used to surface that ``None`` straight into the status list, and
``_prompt_status`` then crashed with ``TypeError: '<' not supported between
instances of 'NoneType' and 'int'`` while formatting the prompt.
"""

import os
import subprocess
import sys

import test_support


def run_prompt(tmp_path, source):
    """Run a snippet in a fresh xonsh that has sourced prompt.xsh."""
    rc = str(test_support.REPO_ROOT / ".config/xonsh/rc.d/prompt.xsh")
    runner = tmp_path / "prompt_runner.xsh"
    with open(runner, "w") as f:
        f.write(f"source {rc!r}\n{source}\n")
    env = dict(os.environ, PYTHONPATH=str(test_support.XONSH_LIB),
               XDG_STATE_HOME=str(tmp_path / "state"))
    cp = subprocess.run([sys.executable, "-m", "xonsh", "--no-rc", str(runner)],
                        capture_output=True, text=True, timeout=20, env=env)
    return cp


def test_pipeline_status_drops_none(tmp_path):
    """An interrupted command (rtn=None) must not put None into statuses."""
    cp = run_prompt(tmp_path, "print(_prompt_pipeline_status(None, 'gs'))")
    assert cp.returncode == 0, cp.stderr
    assert "None" not in cp.stdout


def test_prompt_status_does_not_crash_on_none(tmp_path):
    """Rendering with an interrupted status must not raise TypeError."""
    cp = run_prompt(tmp_path, """
_prompt_state['statuses'] = _prompt_pipeline_status(None, 'gs')
_prompt_state['show_status'] = True
print(repr(_prompt_status()))
""")
    assert cp.returncode == 0, cp.stderr
    assert "TypeError" not in cp.stderr
    assert cp.stdout.strip() == "''"


def test_prompt_status_still_renders_real_error(tmp_path):
    """A genuine nonzero status still shows in the prompt."""
    cp = run_prompt(tmp_path, """
_prompt_state['statuses'] = _prompt_pipeline_status(1, 'gs')
_prompt_state['show_status'] = True
print('1' in _prompt_status())
""")
    assert cp.returncode == 0, cp.stderr
    assert "True" in cp.stdout


def test_pipeline_reports_unknown_stage_separately_from_exit_code(tmp_path):
    cp = run_prompt(tmp_path, """
from types import SimpleNamespace
import re
for stages, rtn in [([0, None], 1), ([1, None], 0), ([0, None], 0), ([None], None), ([1, 0], 0)]:
    XSH.lastcmd = SimpleNamespace(pipestatus=stages)
    _wes_prompt_record_status('first | second', rtn)
    _wes_prompt_choose_status()
    print(re.sub(r'{[^}]*}', '', _prompt_status()).strip() or 'quiet')
""")
    assert cp.returncode == 0, cp.stderr
    assert cp.stdout.splitlines() == ["[0|?] exit 1", "[1|?] exit 0", "quiet", "quiet", "[1|0]"]
