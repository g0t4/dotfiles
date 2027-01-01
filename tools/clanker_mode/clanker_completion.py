"""Completion candidates for Clanker's shell and sub-REPL interfaces."""

from __future__ import annotations

import re
from pathlib import Path

from prompt_toolkit.completion import Completer, Completion

from clanker_attachments import PROMPT_ATTACHMENTS, discover_attachments
from clanker_profiles import PROFILES
from clanker_saved import SavedConversations

DISPLAY_MODES = ("compact", "detailed")

ROOT_COMMANDS = {
    "manage": "Saved context and conversation controls",
    "--display": "Show or set progress detail [compact|detailed]",
    "--auto-investigate": "Automatically isolate tool work [on|off]",
    "--stage": "Chat with the desktop companion",
    "--rsi": "Open the gold self-improvement prompt (visual only)",
    "--pair": "Pair with a Neovim PID",
    "--profile": "Choose a model profile",
    "--retry": "Retry last turn in a separate conversation",
    "--help": "Show Clanker usage",
    "--list": "List saved conversations",
    "--save": "Save the active conversation",
    "--rename": "Rename and save the active conversation",
    "--restore": "Restore a saved conversation",
    "--compact": "Compact active model context",
    "--rollback": "Roll back the prior context turn",
    "--clear": "Clear active model context",
    "--trace": "Print this shell's trace path",
    "--messages": "Active context as JSON or --show panels",
}

MANAGE_COMMANDS = {
    "list": "List saved conversations",
    "save": "Save the active conversation",
    "rename": "Rename and save the active conversation",
    "restore": "Restore a saved conversation",
    "delete": "Delete a saved snapshot, trace, or both",
    "compact": "Compact active model context",
    "rollback": "Roll back the prior context turn",
    "clear": "Clear active model context",
    "trace": "Print this shell's trace path",
    "messages": "Active context as JSON or --show panels",
}

REPL_COMMANDS = {
    "/display": ROOT_COMMANDS["--display"],
    "/auto-investigate": "Automatically isolate tool work [on|off]",
    "/investigate": "Start the request inside an investigation",
    "/stage": "Control the desktop companion",
    "/pair": "Pair with a Neovim PID",
    "/list": "List saved conversations",
    "/save": "Save the active conversation",
    "/rename": "Rename and save the active conversation",
    "/delete": "Delete a saved snapshot, trace, or both",
    "/restore": "Restore a saved conversation",
    "/compact": "Compact active model context",
    "/rollback": "Roll back the prior context turn",
    "/clear": "Clear active model context",
    "/trace": "Print this shell's trace path",
    "/messages": "Active context as JSON or --show panels",
    "/profile": "Choose a model profile",
    "/retry": "Retry last turn in a separate conversation",
    "/help": "Show sub-REPL controls",
    "/exit": "Leave the sub-REPL",
}


DELETE_PARTS = {
    "--both": "Delete snapshot and trace (default)",
    "--saved": "Delete only the saved snapshot",
    "--trace": "Delete only the raw session trace",
}


def _matches(value, prefix, *, substring=False):
    value = value.casefold()
    prefix = prefix.strip("'\"").casefold()
    return prefix in value if substring else value.startswith(prefix)


def attachment_prefix(text):
    match = re.search(r"(?<!\S)/[\w-]*$", text)
    return match[0] if match else None


def attachment_candidates(prefix):
    descriptions = dict.fromkeys(discover_attachments(), "Attach skill") | PROMPT_ATTACHMENTS
    return [
        (f"/{name}", f"/{name}", descriptions[name])
        for name in sorted(descriptions)
        if _matches(f"/{name}", prefix)
    ]


def shell_candidates(args, arg_index, prefix, saved_directory):
    """Return `(value, display, description)` candidates for native Xonsh."""
    literal = args[0].endswith("!")
    if attachment_prefix(prefix) == prefix and (
        literal or arg_index == 1 or args[1] not in ROOT_COMMANDS
    ):
        candidates = attachment_candidates(prefix)
        if arg_index == 1 and _matches("/investigate", prefix):
            candidates.insert(0, ("/investigate", "/investigate", REPL_COMMANDS["/investigate"]))
        return candidates
    if literal:
        return []
    if arg_index == 1:
        return [
            (value, value, description)
            for value, description in ROOT_COMMANDS.items()
            if _matches(value, prefix)
        ]
    if len(args) > 1 and args[1] == "manage" and arg_index == 2:
        return [
            (value, value, description)
            for value, description in MANAGE_COMMANDS.items()
            if _matches(value, prefix)
        ]
    if args[1:arg_index] in (["manage", "messages"], ["--messages"]):
        return [("--show", "--show", "Render Clanker panels")] if _matches("--show", prefix) else []
    if arg_index == 2 and args[1:2] == ["--display"]:
        return [(name, name, "Progress detail") for name in DISPLAY_MODES if _matches(name, prefix)]
    if arg_index == 2 and args[1:2] in (["--profile"], ["--retry"]):
        return [(name, name, profile.base_url) for name, profile in PROFILES.items() if _matches(name, prefix)]
    restore = (
        len(args) > 1
        and args[1] == "--restore"
        and arg_index == 2
        or len(args) > 2
        and args[1:3] == ["manage", "restore"]
        and arg_index == 3
    )
    deleting = args[1:3] == ["manage", "delete"]
    selector_position = deleting and arg_index == 3
    after_selector = deleting and arg_index == 4 and args[3] in DELETE_PARTS
    if not (restore or selector_position or after_selector):
        return []
    selectors = [
        (value, value, description) for value, description in DELETE_PARTS.items()
        if selector_position and _matches(value, prefix)
    ]
    return selectors + [
        (
            repr(snapshot["title"]),
            snapshot["title"],
            f"{snapshot.get('restore_count', 0)} restores",
        )
        for snapshot in SavedConversations(saved_directory).list()
        if _matches(snapshot["title"], prefix, substring=True)
    ]


class ClankerReplCompleter(Completer):
    def __init__(self, saved_directory):
        self.saved_directory = Path(saved_directory)

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if text.startswith("/stage "):
            from clanker_companion import CONTROLS

            prefix = text.partition(" ")[2]
            for name in CONTROLS:
                if _matches(name, prefix):
                    yield Completion(name, start_position=-len(prefix))
            return
        if text.startswith("/messages "):
            prefix = text.partition(" ")[2]
            if _matches("--show", prefix):
                yield Completion("--show", start_position=-len(prefix), display_meta="Render Clanker panels")
            return
        if text.startswith(("/profile ", "/retry ", "/display ")):
            _, _, prefix = text.partition(" ")
            for name in (DISPLAY_MODES if text.startswith("/display ") else PROFILES):
                if _matches(name, prefix):
                    yield Completion(name, start_position=-len(prefix))
            return
        if text.startswith(("/restore ", "/delete ")):
            command, _, prefix = text.partition(" ")
            if command == "/delete":
                selector, space, rest = prefix.partition(" ")
                if space and selector in DELETE_PARTS:
                    prefix = rest
                else:
                    for value, description in DELETE_PARTS.items():
                        if _matches(value, prefix):
                            yield Completion(value, start_position=-len(prefix), display_meta=description)
            for snapshot in SavedConversations(self.saved_directory).list():
                title = snapshot["title"]
                if _matches(title, prefix, substring=True):
                    yield Completion(
                        title,
                        start_position=-len(prefix),
                        display=title,
                        display_meta=f"{snapshot.get('restore_count', 0)} restores",
                    )
            return
        prefix = attachment_prefix(text)
        if prefix is None:
            return
        if prefix == text:
            for value, description in REPL_COMMANDS.items():
                if _matches(value, prefix):
                    yield Completion(value, start_position=-len(prefix), display_meta=description)
        if text.split(maxsplit=1)[0] not in REPL_COMMANDS or prefix == text or text.startswith("/investigate "):
            for value, _, description in attachment_candidates(prefix):
                if prefix != text or value not in REPL_COMMANDS:
                    yield Completion(value, start_position=-len(prefix), display_meta=description)
