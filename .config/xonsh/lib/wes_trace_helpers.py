"""Trace shortcuts: Fish owns the tools; Xonsh owns command-line expansion."""

from __future__ import annotations

import re
import os
from pathlib import Path

from wes_abbreviations import abbr
from wes_fish_bridge import fish_function_stream_tty_invoke


FISH_FUNCTIONS = (
    "doctor_show_tty_fish",
    "ask_rewrite_diff_reviewer",
    "love_agents",
    "love_fim",
    "love_rewrites",
    "love_shell",
    "notes_about_trace",
    "rag_indexer",
    "rag_validate_index",
    "strip_trailing_newline",
    "mcp_server_semantic_grep",
)

abbr('bt', 'browse_traces')
abbr('bta', 'browse_traces agents')
abbr('btcm', 'browse_traces clanker_mode')
abbr('btp', 'browse_traces predictions')
abbr('btk', 'browse_traces ~/knowledge/traces/')
abbr('bth', 'browse_traces .') # think [h]ere ... like `oh` for `open .` (open here)
abbr('btrag', 'browse_traces rag')
abbr('btre', 'browse_traces rewrite')
abbr('btsh', 'browse_traces shell')
abbr('btsr', 'browse_traces slop_reel')

abbr('td', 'trace_dump')
abbr('pii', 'pii_scanner')
abbr('ri', 'rag_indexer')
abbr('rvi', 'rag_validate_index')
abbr('rag_rebuilder', 'time rag_indexer --rebuild --info')
abbr('nreadme', "nvim README.md -c ':tabonly'")
abbr('nNOTES', "nvim NOTES.yml -c ':tabonly'")


def single_quote(value):
    """Xonsh/Fish single-quoted literal (POSIX quote concatenation is invalid here)."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"

def double_quote(value):
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def trace_files(*, recursive=False):
    # Deterministic selection, including names containing spaces. Avoid walking
    # a repository's Git internals when looking for a nested capture. Uses a
    # single os.walk pass (faster, and includes hidden files) rather than glob.
    matches = []
    if recursive:
        for root, dirs, names in os.walk('.'):
            # Prune .git internals so we don't churn through repo metadata.
            dirs[:] = [d for d in dirs if d != '.git']
            for name in names:
                if name.endswith('-trace.json') or name.endswith('.jsonl'):
                    matches.append(Path(os.path.join(root, name)))
    else:
        for name in os.listdir('.'):
            if name.endswith('-trace.json') or name.endswith('.jsonl'):
                path = Path(name)
                if path.is_file() and '.git' not in path.parts:
                    matches.append(path)
    return sorted(matches)


def expand_trace_file(context, match):
    trace_number = match.group(2)
    files = trace_files()
    if trace_number == "":
        selected = files[-1] if len(files) > 0 else None  # default to last
    else:
        trace_number = int(trace_number)
        if trace_number < 0:
            selected = files[trace_number]
        else:
            selected = files[trace_number - 1]

    parts: list[str] = []
    if match.group(3):
        parts.append("--all")

    cmd_prefix = match.group(1)
    if cmd_prefix == "t":
        if selected is not None:
            # AskViewTrace forwards its raw arguments to `terminal view_trace`.
            # Quote once for that shell, then again below for `nvim -c`.
            parts.append(single_quote("./" + str(selected)))

        # example:
        #   nvim -c 'AskViewTrace \'./1790154300-trace.json\''

        # Always close the quote. The abbreviation engine preserves text following
        # this token; no Fish commandline call or dangling quote is needed.
        return "nvim -c " + double_quote(" ".join(["AskViewTrace"] + parts))

    # vt / vtt
    command = "view_trace" if cmd_prefix == "vt" else "view_trace_tui"
    if selected is not None:
        parts.append(str(selected))
    return f"{command} {' '.join(parts)}"


def expand_trace_message(context, match):
    message_num_base0 = int(match.group(2)) - 1
    # Apply the upper bound independently to each input trace, unlike asking
    # Fish to compare an integer with jq's potentially multi-file output.
    query = f".request_body.messages | .[([{message_num_base0}, length - 1] | min)]"
    if match.group(1) == "tc":
        query += ".tool_calls[].function.arguments"
        return "jq -r " + single_quote(query) + " ./*-trace.json | jq -r '.command_line // .code'"
    return "jq " + single_quote(query) + " ./*-trace.json"


def expand_message_field(context, match):
    files = trace_files(recursive=True)
    if not files:
        raise ValueError("No *-trace.json file found below the current directory")
    suffix, message_num_base1 = match.groups()
    message_num_base0 = int(message_num_base1) - 1
    field, tail = {
        "": ("", ""),
        "r": (".reasoning_content", " -r"),
        "c": (".content", " -r"),
        "f": (".tool_calls[0].function", ""),
        "args": (".tool_calls[0].function.arguments", " -r | jq '.'"),
        "patch": (".tool_calls[0].function.arguments", " -r | jq '.patch' -r | bat -l patch"),
    }[suffix or ""]
    query = f".request_body.messages[{message_num_base0}]{field}"
    return "cat " + single_quote("./" + str(files[0])) + " | jq " + single_quote(query) + tail


def register_trace_helpers(aliases, dotfiles):
    for name in FISH_FUNCTIONS:
        aliases[name] = fish_function_stream_tty_invoke(name)
    for trigger in ("nat", "notes_about_trace"):
        abbr(trigger, "notes_about_trace '%'", cursor_marker="%")
    abbr('vtw', 'view_trace --watch')
    abbr(re.compile(r"(t|vt|vtt)(-?\d*)(a?)"), expand_trace_file)
    abbr(re.compile(r"(tm|tc)(\d+)"), expand_trace_message)
    # abbr("tc", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[].function' ./*-trace.json") # arguments are json stringified so they're harder to reason about here... hence next that expands an arguments object next to name
    # abbr("tc", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {name, arguments: (.arguments | fromjson)}' ./*-trace.json") # puts function name and deserialized args json onto a single object!
    abbr("tc", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {(.name): (.arguments | fromjson)}' ./*-trace.json") # key is tool name and value is now the arguments object!
    #
    # * full args object per tool type
    abbr("tc_tools_used", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {(.name): (.arguments | fromjson)}' ./*-trace.json | jq 'keys | .[]' --raw-output | sort | uniq -c ")
    #
    abbr("tc_run_process", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {(.name): (.arguments | fromjson)}' ./*-trace.json | jq 'select(.run_process) | .run_process'")
    abbr("tc_run_xonsh", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {(.name): (.arguments | fromjson)}' ./*-trace.json | jq 'select(.run_xonsh) | .run_xonsh'")
    abbr("tc_run_in_neovim", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {(.name): (.arguments | fromjson)}' ./*-trace.json | jq 'select(.run_in_neovim) | .run_in_neovim'")
    abbr("tc_apply_patch", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {(.name): (.arguments | fromjson)}' ./*-trace.json | jq 'select(.apply_patch) | .apply_patch'")
    abbr("tc_fetch", "jq --raw-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[] | .function | {(.name): (.arguments | fromjson)}' ./*-trace.json | jq 'select(.fetch) | .fetch'")
    #
    # * key tool argument
    abbr("tc_commandline", "jq --join-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[].function | select(.name == \"run_process\") | .arguments | fromjson | select(.command_line) | (.command_line | tostring) + \"\\n\\n\\n\"' ./*-trace.json") # add net of two blank lines to split things apart (3 \n => 2 blank lines)
    abbr("tc_xonsh", "jq --join-output '.request_body.messages[] | select(.tool_calls) | .tool_calls[].function | select(.name == \"run_xonsh\") | .arguments | fromjson | select(.code) | (.code | tostring) + \"\\n\\n\\n\"' ./*-trace.json") # add net of two blank lines to split things apart (3 \n => 2 blank lines)
    #
    # abbr("tc_results_too", "jq '.request_body.messages[] | select(.role == \"tool\") | .content | fromjson' ./*-trace.json")
    abbr("tc_results_too", "jq --join-output '.request_body.messages[] | select(.role == \"tool\") | .content + \"\\n\\n######################\\n\\n\"' ./*-trace.json")
    #
    abbr(re.compile(r"msg(r|f|c|args|patch)?(\d+)"), expand_message_field, position="anywhere")
    timing_query = ".request_body.messages[].timings | select(.) | [.cache_n, .prompt_n, .predicted_n] | @tsv"
    totals = '{a+=$1; b+=$2; c+=$3} END {print a "\\t" b "\\t" c}'
    abbr("trace_timings", "jq -r " + single_quote(timing_query)
         + " ./*-trace.json | awk " + single_quote(totals))

    abbr("cr", ".content -r", commands=("jq"), position="anywhere")

