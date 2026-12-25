"""Register run_<script> npm abbreviations for package.json scopes on cd.

Registration happens on a background thread so the prompt is never blocked;
if the abbreviations arrive after typing began they simply apply to the next
prompt. Mirrors auto-venv-on-cd-specific.xsh.
"""

import os

from xonsh.events import events

import wes_abbreviations
from wes_local_config import AutoPackageJsonAbbreviations
from wes_logging import ensure_logger_is_setup, get_wes_logger


ensure_logger_is_setup()
log = get_wes_logger("auto_package_json.events")
_wes_auto_package_json = AutoPackageJsonAbbreviations(
    wes_abbreviations.XONSH_ABBREVIATIONS
)


@events.on_chdir
def _wes_auto_package_json_on_chdir(olddir, newdir, **_):
    log.debug("on_chdir olddir=%r newdir=%r", olddir, newdir)
    _wes_auto_package_json.update(newdir)


# Register for the directory in which this interactive shell started.
_wes_auto_package_json.update(os.getcwd())
