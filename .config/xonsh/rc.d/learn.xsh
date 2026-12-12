import rich

from xonsh.built_ins import XSH
from xonsh.events import events
from xonsh.parsers.lexer import Lexer

from prompt_toolkit.keys import Keys

import logging
from wes_logging import ensure_logger_is_setup, get_wes_logger

log = get_wes_logger("learn")
log.setLevel(logging.INFO)  # only failures (effectively shuts up the logger)

def dump_keymaps():
    return XSH.shell.shell.prompter.app.key_bindings.bindings

def dump_keymaps2():
    # TODO which one shows everything?
    return XSH.shell.shell.prompter.app.key_processor._bindings._key_bindings.bindings

def dump_events():
    rich.print(events)

# app = XSH.shell.prompter.app
# bindings = app.key_bindings.bindings
#
# for binding in bindings:
#     keys = " ".join(map(str, binding.keys))
#     handler = getattr(binding.handler, "__name__", repr(binding.handler))
#     if "control" in keys.lower():
#         print(keys, handler)

def what_shell():
    return "xonsh"

# @events.on_ptk_create
# def _wes_learn(bindings, **_):
#     print("_wes_learn bindings registered")
#
#     @bindings.add('a', 'b')
#     def _(event):
#         " Do something if 'a' is pressed and then 'b' is pressed. "
#         print("this is why timeoutlen matters :)")
import codecs
import stat
from pathlib import Path

def is_text_file(target_path):
    try:
        mode = target_path.stat().st_mode
        if not stat.S_ISREG(mode) or mode & 0o111:
            return False

        with target_path.open("rb") as f:
            data = f.read(8192)

        decoder = codecs.getincrementaldecoder("utf-8")()
        text = decoder.decode(data, final=len(data) < 8192)

    except (OSError, UnicodeDecodeError, ValueError):
        return False

    return all(c.isprintable() or c in {"\n", "\r", "\t"} for c in text)


@events.on_transform_command
def implicit_cat(cmd, **kwargs):
    target_path = Path(cmd.strip()).expanduser()

    if not is_text_file(target_path):
        return None

    return f"highlight -- {str(target_path)!r}"


import shlex

# @events.on_command_not_found
# def wes_clanker_fallback(cmd, **kwargs):
#     if not cmd or cmd[0] == "clank":
#         return None
#
#     prompt = (
#         f"Hi Clanker 👋! Dear friend 🥰!!!!\n\n"
#         "I am writing to you from xonsh's 🐚 on_command_not_found event\n"
#         f"Two possibilities\n"
#         "1. I intended to talk to you\n"
#         "2. OR, I fucked up running a command 😭 \n\n"
#         "I trust you to discern which :)\n"
#         "\n"
#         "THANK YOU! 🤗\n\n"
#         f"Here's the prompt I submitted: {shlex.join(cmd)}"
#     )
#
#     ![clank @(prompt)]
#     return ["/usr/bin/true"] # weird crap if you try to pass back `clank` as a command here... it will return original error message still b/c it cannot find clank either
#     # so pass a known command when done... and before that just run clank mode directly

@events.on_command_not_found
def wes_command_not_found(cmd, **kwargs):
    rich.print(f"[red]Command not found...[/]\n    {cmd=}\n")
    if kwargs:
        rich.print(f"    {kwargs=}")
    # return {"cmd": ["echo","do", "something", "else" ...] + cmd, "env": {"FOO": "BAR"}}

# @events.on_precommand # cannot raise or otherwise stop execution, so likely use on_postcommand if you want to warn so it shows right after output (on_precommand puts it before and might be missed if lots of output)
@events.on_postcommand
def wes_habituate_new_commands_warnings(cmd: str, **kwargs):
    """
    sometimes I want to use a new command/subcommand to do some task... and I have a habit of using the old command/subcommand
    so, how about pester me with a warning when I do so! so I remember to do things different until I stop using the "old" way
    """
    if cmd is None:
        return

    # * avoid using `git checkout` entirely
    if "git checkout" in cmd:
        rich.print("\n\n[bold yellow]⚠️  Habit warning:[/] `git checkout` is deprecated in favor of `git switch`/`git restore`")
    # TODO add more warnings!


@events.on_transform_command
def wes_colorful_output(cmd: str, **kwargs):
    if cmd is None:
        return
    cmd = cmd.strip()  # strip trailing \n on submit
    tokens = Lexer().split(cmd)
    if not any(tokens):
        return

    first_token = tokens[0]

    if first_token == "command":
        # when I use `command` I am expressly requesting to not make changes to what I am running (i.e. my overrides for cat, or even these coloring of output)
        return

    if first_token == "docker":
        if "docker compose config" in cmd:
            if not "| highlight -l yaml" in cmd:
                return f"{cmd} | highlight -l yaml"
            return

        # these have grc configs (my custom ones in .grc/grc.conf + stock grc confs) so colorize with grc
        #   (same list as the `grc docker ...` aliases in zsh/universals/3-last/docker-specific.zsh)
        docker_subcommands_with_grc_configs = (
            "compose ps",
            "compose ls",
            "container ps",
            "container ls",
            "docker ps",  # plain `docker ps` (covered by stock conf.dockerps)
            "image ls",
            "image list",
            "images",
            "volume ls",
            "volume list",
            "buildx ls",
            "buildx list",
            "network ls",
            "docker info",  # explicit so we don't colorize `docker <subcommand> info` (b/c substring match!)
            "docker system info",  # my grc.conf maps `docker( system|) info` -> conf.dockerversion
            "version",
        )
        docker_subcommand_is_grc_configured = any(subcommand in cmd for subcommand in docker_subcommands_with_grc_configs)
        if docker_subcommand_is_grc_configured:
            if not cmd.startswith("grc "):
                return f"grc {cmd}"

    # PRN add commands from docker that I had setup with `grcify` that I removed in the fish configs too
    if first_token == "kubectl":
        if "-o yaml" in cmd:
            if not "| highlight -l yaml" in cmd:
                return f"{cmd} | highlight -l yaml"
        elif "-o json" in cmd:
            if not "| highlight -l json" in cmd:
                return f"{cmd} | highlight -l json"
        return  # nothing == no changes

    if cmd.startswith("hf datasets info"):
        if not "| highlight -l json" in cmd:
            return f"{cmd} | highlight -l json"

    if "/v1/models" in cmd:
        # this might upset me at some point, we shall see... endswith might work better
        if not "| jq" in cmd:
            return f"{cmd} | jq"

    # Interactive cat handles Markdown through our palette. Keep rendering
    # explicit (e.g. glow file.md), rather than appending another formatter.


# @events.on_pre_cmdloop
# def _event_show_tip(**kw):
#     import random
#     tips = ["Use Tab for completion", "Try 'xonfig' to configure xonsh"]
#     print("Tip:", random.choice(tips))


# TODO later today you'll have time for this
# def test_subprocess_run():
#     import subprocess
#     subprocess.run(["fish", "-ic", "isatty stdin"]) # true
#     subprocess.run(["fish", "-ic", "isatty stdout"]) # true
#     echo foo | fish -ic "isatty stdin" # fails
#     fish -ic "isatty stdout" | cat # fails
# aliases['test_run'] = ... setup aliased function and see how stdin/stdout works in that model


import signal

def sighup_history_flush():
    log.info("history flush")
    @.history.flush(at_exit=False)

try:
    # iTerm2 sends SIGHUP when you Close (Cmd+W) a pane... after the timeout duration (you can undo closing for X seconds)
    # currently, xonsh is not flushing history on SIGHUP, so I lose history when I use Close Window in iTerm2... I wanna keep using it and fix history, hence this stopgap
    # note I could resort to always using ctrl+d but I won't remember that until after I've lost recent history :) ... don't fight it
    # alternative: override Cmd+W and if it is xonsh then just immediately Ctrl+D the shell to exit which does flush history with JSON backend (at least)
    if $XONSH_VERSION > "0.25":
        log.info("you're using a new major version of xonsh, did they fix SIGHUP to flush history with JSON backend? if so drop this old stopgap")
    signal.signal(signalnum=signal.SIGHUP, handler=sighup_history_flush)
except (OSError, RuntimeError, ValueError):
    log.info("failed to register SIGHUP")


###############################################################################
# LEARNING: non-blocking background work at shell startup (on_post_init)
# Both examples sleep 2s in the background then print/fire a reminder.
# Events fire handlers SYNCHRONOUSLY -- xonsh does NOT await coroutine handlers.
# So the pattern is: hook the event, then spawn a daemon thread yourself.
# Uncomment one (or both) of the on_post_init blocks below to play with it.
# These are fire-and-forget daemon threads: they die with the shell.
###############################################################################

import threading
import time


# -----------------------------------------------------------------------------
# Example 1: threading.Thread (plain Python)
# The simplest, most "xonsh-native" way to avoid blocking startup.
# -----------------------------------------------------------------------------
def _learn_startup_bg_thread():
    time.sleep(2)  # simulate some slow initialization
    print("learn.xsh: [Thread] background task finished after 2s!")


# @events.on_post_init
# def _learn_on_post_init_thread(**kwargs):
#     threading.Thread(
#         target=_learn_startup_bg_thread,
#         daemon=True,  # don't block shell shutdown
#     ).start()
#     print("learn.xsh: [Thread] background task started (won't block prompt)")


# -----------------------------------------------------------------------------
# Example 2: asyncio (run a coroutine in the background)
# Since event handlers are sync, we wrap asyncio.run() inside a thread.
# This is the clean way to schedule a coroutine from a blocking handler.
# -----------------------------------------------------------------------------
import asyncio


async def _learn_startup_bg_coro():
    await asyncio.sleep(2)
    print("learn.xsh: [asyncio] coroutine finished after 2s!")


def _learn_run_async_task():
    asyncio.run(_learn_startup_bg_coro())


# @events.on_post_init
# def _learn_on_post_init_async(**kwargs):
#     threading.Thread(
#         target=_learn_run_async_task,
#         daemon=True,
#     ).start()
#     print("learn.xsh: [asyncio] coroutine scheduled (won't block prompt)")
