"""Acquire a controlling terminal in a fresh process, away from Qt's threads."""

import os
import sys

os.login_tty(int(sys.argv[1]))
os.environ["PIP_ROT_PROMPT_FD"] = sys.argv[2]
shell = os.path.expanduser("~/.local/bin/xonsh")
os.execv(shell, [shell, "--login"])
