"""Package-manager and hardware-inspection abbreviations.

nsfull now lives in tools/nsfull (installable global command via the root
pyproject.toml scripts); this alias just delegates so abbreviations like
``ns``/``nss`` keep working.
"""

import shutil

from wes_packages_hardware import (
    register_wes_packages_hardware,
)


$WATCH_INTERVAL = 0.5
$WATCH_COMMAND = "viddy" if shutil.which("viddy") else "watch"
register_wes_packages_hardware()


aliases["nsfull"] = ["nsfull"]

abbr("nsfa", "nsfull %", cursor_marker="%")  # nsfull with grep filter

abbr("ns", "nsfull")  # override fish nvidia-smi to nsfull (full cmdline + args)
abbr("nss", "nsfull --short")  # nsfull with short (compact) output
