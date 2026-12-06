"""Replay commit or working-directory decisions from the private nsfull trace. Print one JSON result per request.

Usage: python3 xonsh_commit.py TRACE --repeats 5 > private-results.jsonl
Use --experiment cwd for the initial and post-cd working-directory comparisons.
The trace and generated calls contain private data. Requests go to the LAN model.
"""

import argparse
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

URL = "http://ask.lan:8014/v1/chat/completions"
MODEL = "deepseek-v4-flash-vision"
EXAMPLE = '''
```xonsh
message = """Summarize the change

Explain why it was needed."""
git commit --author="Clanker Mode <wes.mcclure+clanker_mode@gmail.com>" -m @(message)
```
'''
WARNING = "Hint: For a commit message spanning physical lines, use a triple-quoted Python string."
CASES = ("original", "tool-example", "system-example", "error-original", "error-hint")


CWD_CUTOFFS = {"startup": 5, "after-cd": 12}
CWD_CASES = tuple(f"{point}/{variant}" for point in CWD_CUTOFFS for variant in ("original", "cwd"))


REPO_LIST_CASES = ("startup/original", "startup/cwd", "no-list/original", "no-list/cwd")


def payload(records, case):
    # One-based message 162 ends at sequence 242, message 164 at sequence 245.
    cutoff = 245 if case.startswith("error-") else 242
    if case in CWD_CASES:
        cutoff = CWD_CUTOFFS[case.split("/")[0]]
    if case.startswith(("no-list/", "no-convention/")):
        cutoff = CWD_CUTOFFS["startup"]
    messages = []
    for record in records:
        if record["sequence"] > cutoff:
            break
        if record["type"] == "tools":
            tools = record["tools"]
        if record["type"] == "message":
            messages.append(record["message"].copy())
    if case.startswith(("no-list/", "no-convention/")):
        before, listing = messages[0]["content"].split("Primary repos you'll work with:\n", 1)
        _, after = listing.split("\n\n", 1)
        messages[0]["content"] = before + after
    if case.startswith("no-convention/"):
        messages[0]["content"] = messages[0]["content"].replace(
            "I clone with a simple convention: ~/repos/[host]/[org]/[repo_name]\n\n", ""
        )
    if case.endswith("/cwd"):
        messages[0]["content"] += "\nInitial working directory: ~/repos/github/g0t4/dotfiles\n"
    if case == "tool-example":
        tools = json.loads(json.dumps(tools))
        shell = next(t["function"] for t in tools if t["function"]["name"] == "execute_in_current_xonsh")
        shell["description"] += "\n" + EXAMPLE
    if case == "system-example":
        before, after = messages[0]["content"].split("## Repo layout", 1)
        messages[0]["content"] = before + EXAMPLE + "\n## Repo layout" + after
    if case == "error-hint":
        messages[-1]["content"] += "\n" + WARNING
    return dict(model=MODEL, messages=messages, tools=tools)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--experiment", choices=("commit", "cwd", "repo-list", "no-convention"), default="commit")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--url", default=URL, help="LAN chat completions endpoint")
    args = parser.parse_args()
    cases = {"commit": CASES, "cwd": CWD_CASES, "repo-list": REPO_LIST_CASES,
             "no-convention": ("no-convention/original", "no-convention/cwd")}[args.experiment]
    records = [json.loads(line) for line in args.trace.read_text().splitlines()]
    by_seq = {r["sequence"]: r for r in records}
    if "SyntaxError: code: ~" not in by_seq[245]["message"]["content"] or "git commit" not in str(by_seq[244]["message"]["tool_calls"]):
        parser.error("Expected the nsfull trace with the failed commit at sequences 244–245")
    for trial in range(args.repeats):
        for case in cases[trial % len(cases):] + cases[:trial % len(cases)]:
            body = payload(records, case)
            body["model"] = args.model
            data = json.dumps(body).encode()
            request = Request(args.url, data=data, headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=180) as response:
                result = json.load(response)
            choice = result["choices"][0]
            print(json.dumps(dict(case=case, trial=trial + 1, model=result["model"],
                                  finish_reason=choice["finish_reason"], message=choice["message"])), flush=True)
            print(f"Finished {case}, trial {trial + 1}", file=sys.stderr)


if __name__ == "__main__":
    main()
