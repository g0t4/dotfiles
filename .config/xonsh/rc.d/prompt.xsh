"""Xonsh port of fish/load_last_interactive_only/prompt.fish."""

from xonsh.built_ins import XSH
from xonsh.events import events
from wes_shell_highlight import prompt_color

import getpass
import os
import re
import signal
import socket

# from wes_logging import get_wes_logger
# log = get_wes_logger("prompt")


_prompt_state = {
    "command_generation": 0,
    "displayed_generation": 0,
    "statuses": [],
    "return_code": None,
    "show_status": False,
}


def _prompt_flag(name):
    """Accept both the original Fish-style name and an uppercase Xonsh name."""
    return bool(@.env.get(name) or @.env.get(name.upper()))


def _prompt_repo_info(cwd):
    """Resolve ``~/repos/<host>/<org>/<repo>`` without spawning Git."""
    cwd = os.path.realpath(cwd)
    repos = os.path.realpath(os.path.join(os.path.expanduser("~"), "repos"))
    relative = os.path.relpath(cwd, repos)
    if relative == os.pardir or relative.startswith(os.pardir + os.sep):
        return cwd, ""

    parts = relative.split(os.sep)
    if len(parts) < 3:
        return cwd, ""

    root = os.path.join(repos, *parts[:3])
    prefix = os.path.join(*parts[3:]) if len(parts) > 3 else ""
    return root, prefix


def _prompt_verbose_pwd(cwd):
    repo_root, prefix = _prompt_repo_info(cwd)
    match = re.match(r"(?P<host_dir>.*/(?:bitbucket|github|gitlab))/(?P<repo>.*)", repo_root)

    if match:
        value = (
            "{RESET}"
            + match.group("host_dir")
            + "/" + prompt_color("builtin", "CYAN")
            + match.group("repo")
        )
    else:
        value = "{RESET}" + repo_root

    if prefix:
        value += "/" + prompt_color("number", "YELLOW") + prefix
    return value


def _prompt_login():
    if _prompt_flag("wes_recording_youtube_shorts_need_small_prompt"):
        return ""

    # parts = ["🪣"]
    # parts = ["🐽"]
    parts = []
    virtual_env = @.env.get("VIRTUAL_ENV")
    if virtual_env:
        parts.append(prompt_color("builtin", "CYAN") + "\ue73c")
        if _prompt_flag("show_verbose_prompt"):
            parent = os.path.basename(os.path.dirname(virtual_env))
            base = os.path.basename(virtual_env)
            parts.append(f" ({parent}/{base})")
        parts.append("{RESET} ")

    hostname = socket.gethostname()
    if _prompt_flag("show_verbose_prompt"):
        parts.append(f"{getpass.getuser()}@{hostname}")
        return "".join(parts)

    if hostname.startswith("mbp"):
        if @.env.get("SSH_CONNECTION"):
            parts.append(prompt_color("builtin", "CYAN") + "󰌘 {RESET}")
        parts.append("mac")
    else:
        parts.append(re.sub(r"\.(?:lan|local)$", "", hostname))
    return "".join(parts)


def _prompt_pwd():
    if _prompt_flag("wes_recording_youtube_shorts_need_small_prompt"):
        return ""

    cwd = os.path.realpath(os.getcwd())
    home = os.path.realpath(os.path.expanduser("~"))

    if _prompt_flag("show_verbose_prompt"):
        return _prompt_verbose_pwd(cwd)

    color = prompt_color("error", "RED") if os.geteuid() == 0 else prompt_color("string", "GREEN")

    hf_base = os.path.join(home, "repos/huggingface.co")
    if cwd.startswith(hf_base + os.sep):
        return color + "hf:" + os.path.relpath(cwd, hf_base)

    ask_base = os.path.join(home, "repos/github/g0t4/datasets/ask_traces")
    if cwd.startswith(ask_base + os.sep):
        relative = os.path.relpath(cwd, ask_base)
        category, separator, rest = relative.partition(os.sep)
        return color + category + ((":" + rest) if separator else "")

    if cwd.startswith(os.path.join(home, "repos/github/g0t4/course")):
        return color + "course"
    private_repo_prefix = os.path.join(home, "repos/github/g0t4/private")
    if cwd.startswith(private_repo_prefix):
        # shows as PRIVATE-foo-repo/bar/baz so it is always clear where I am at but also never loses PRIVATE label
        return color + "PRIVATE" + cwd[len(private_repo_prefix):]

    repo_root, prefix = _prompt_repo_info(cwd)
    if not prefix and re.match(r".*/(?:bitbucket|github|gitlab)/.+", repo_root):
        host_marker = re.search(r"/(?:bitbucket|github|gitlab)/", repo_root)
        return prompt_color("builtin", "CYAN") + repo_root[host_marker.end():]

    if cwd == home:
        return color + "~"
    return color + os.path.basename(cwd)


def _prompt_signal_name(return_code):
    signum = -return_code if return_code < 0 else return_code - 128
    if 0 < signum < signal.NSIG:
        try:
            return signal.Signals(signum).name
        except ValueError:
            pass
    return str(return_code)


def _prompt_status():
    if not _prompt_state["show_status"]:
        return ""

    statuses = _prompt_state["statuses"]
    if not statuses:
        # Nothing to show (e.g. every command was interrupted). Leave the
        # prompt clean instead of crashing on a None comparison.
        return ""

    error = prompt_color("error", "RED")
    bold_error = prompt_color("error", "RED", bold=True)
    rendered = []
    for status in statuses:
        if status is None:
            rendered.append(error + "?")
            continue
        value = _prompt_signal_name(status) if status < 0 or status > 128 else str(status)
        color = error if status == 0 else bold_error
        rendered.append(color + value)
    return_code = _prompt_state["return_code"]
    suffix = f" exit {return_code}" if None in statuses and return_code is not None else ""
    return error + "[" + (error + "|").join(rendered) + error + "]" + suffix + "{RESET}\n"


def _prompt_pipeline_status(rtn, cmd):
    pipeline = getattr(XSH, "lastcmd", None)
    statuses = list(getattr(pipeline, "pipestatus", []) or [])
    # Python commands leave the previous subprocess pipeline in lastcmd.
    if "|" not in cmd or not statuses:
        return [] if rtn is None else [rtn]
    return statuses


@events.on_postcommand
def _wes_prompt_record_status(cmd, rtn, **_):
    _prompt_state["command_generation"] += 1
    _prompt_state["return_code"] = rtn
    _prompt_state["statuses"] = _prompt_pipeline_status(rtn, cmd)


@events.on_pre_prompt_format
def _wes_prompt_choose_status(**_):
    generation = _prompt_state["command_generation"]
    is_new_command = generation != _prompt_state["displayed_generation"]
    _prompt_state["show_status"] = is_new_command and (
        bool(_prompt_state["return_code"]) or any(_prompt_state["statuses"])
    )
    _prompt_state["displayed_generation"] = generation


$PROMPT_FIELDS["wes_status"] = _prompt_status
$PROMPT_FIELDS["wes_login"] = _prompt_login
$PROMPT_FIELDS["wes_pwd"] = _prompt_pwd

# iTerm2's rc.d integration wraps this with its OSC 133 prompt markers.
$PROMPT = "{wes_status}{wes_login} {wes_pwd}{RESET} @ "
$RIGHT_PROMPT = ""
$TITLE = "{user}"

# iterm2.xsh always exposes its helper object, including on unsupported or
# non-iTerm terminals. Only wrap when it actually registered the OSC fields.
if bool(@.env.get("ITERM2_INTEGRATION", False)) and hasattr(XSH, "iterm2"):
    XSH.iterm2.add_iterm2_to_prompt()
