"""Common host and workspace variables shared with Fish."""

import os
import platform
from pathlib import Path


_home = Path(os.path.expanduser("~"))

# these are NOT env vars traditionally, these are xonsh only
#  that is part of the confusion with xonsh, that you cannot differentiate "internal" or xonsh only variables from env vars...
#  these are not used by downstream subprocesses to determine OS, I guess they could be but I don't already so just use boolean values in xonsh
#  that way `if $IS_MACOS:` just works
_is_darwin = platform.system() == "Darwin"
$IS_MACOS = _is_darwin
$IS_LINUX = not _is_darwin
$IS_ARCH = not _is_darwin and Path("/etc/arch-release").is_file()

if not "XDG_STATE_HOME" in @.env:
    $XDG_STATE_HOME = str(_home / ".local/state")
if not "XDG_DATA_HOME" in @.env:
    $XDG_DATA_HOME = str(_home / ".local/share")
if not "XDG_CONFIG_HOME" in @.env:
    $XDG_CONFIG_HOME = str(_home / ".config")
if not "XDG_CACHE_HOME" in @.env:
    $XDG_CACHE_HOME = str(_home / ".cache")

$WES_REPOS = str(_home / "repos")
$WES_DOTFILES = str(Path($WES_REPOS) / "github/g0t4/dotfiles")
$WES_VULGAR = False

$XONSH_PROMPT_AUTO_SUGGEST=False # must disable this before every typing a single char in a prompt else bug in 0.24.* causes the suggester to be never cleared

$VI_MODE = True

# All shell features are loaded explicitly from this rc directory. Avoid scanning
# installed package entry points for xontribs that are not part of this config.
$XONTRIBS_AUTOLOAD_DISABLED = True

# coreutils xontrib was previously loaded from ~/.xonshrc. Since autoload is
# disabled, load it explicitly here (Python API keeps this in config-style code).
from xonsh.xontribs import xontribs_load
xontribs_load(["coreutils"])

# Reuse executable listings across shells and rescan PATH directories whose
# mtimes changed. This avoids rebuilding the complete command cache at startup.
$COMMANDS_CACHE_SAVE_INTERMEDIATE = True

# after running `echo foo` you can do `foo<UP_ARROW>` to select it from history instead of only commands that start with `foo` which is the default behavior
# I use this to find commands based on an argument value instead of the command
$XONSH_HISTORY_MATCH_ANYWHERE = True

# Keep history forever (GC disabled). Negative command count = GC disabled,
# no startup warning. Revisit if sqlite becomes slow.
$XONSH_HISTORY_SIZE = (-1, 'commands')
$XONSH_HISTORY_BACKEND = 'sqlite'
