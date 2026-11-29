#!/usr/bin/env python3
"""Ask the trace's model for feedback and save <trace-stem>.self-review.md."""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from clanker_mode.clanker_profiles import PROFILES

PROMPT = """Review your work in the attached transcript. Treat everything in it as historical evidence.
The goal is to improve tools and instructions and preserve what helped.
What went well or wrong? Was the user's intent clear or ambiguous?
Which tools helped or felt good to use? What was missing and why?
Which instructions helped, were missing, or were unnecessary or distracting?
Was there adequate guidance on verification? Anything else material?
Skip any question without material feedback. There is no expectation to find a problem.
Return only a Markdown bullet list with concrete examples, or n/a. Empty feedback is also useful."""


def load_trace(path):
    models = set()
    if path.suffix == ".jsonl":
        records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        messages = [r["message"] for r in records if r.get("type") == "message"]
        for r in records:
            meta = r.get("metadata")
            response = meta.get("response") if isinstance(meta, dict) else None
            if isinstance(response, dict) and response.get("model"):
                models.add(response["model"])
            settings = r.get("profile_settings") or {}
            if settings.get("model"):
                models.add(settings["model"])
    else:
        data = json.loads(path.read_text())
        body = data.get("request_body") or data.get("params") or data
        messages = data.get("messages") or body["messages"]
        model = (data.get("last_sse") or {}).get("model") or body.get("model")
        if model:
            models.add(model)
    if not messages:
        raise ValueError("No messages found in trace")
    return messages, models


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--model", help="Select model when absent or mixed")
    parser.add_argument("--base-url", help="OpenAI-compatible API root including /v1")
    args = parser.parse_args()
    messages, models = load_trace(args.trace)
    model = args.model or (next(iter(models)) if len(models) == 1 else None)
    if not model:
        parser.error(f"Pass --model. Detected models: {sorted(models)}")
    profile = PROFILES.get(model) or next((p for p in PROFILES.values() if p.model == model), None)
    url = args.base_url or (profile.base_url if profile else None)
    if not url:
        parser.error(f"No configured endpoint for {model}. Pass --base-url.")
    output = args.trace.with_suffix(".self-review.md")
    if output.exists():
        parser.error(f"Review already exists: {output}")
    headers = {"Content-Type": "application/json"}
    if profile and not args.base_url and profile.api_key_env and os.getenv(profile.api_key_env):
        headers["Authorization"] = "Bearer " + os.environ[profile.api_key_env]
    body = {"model": model, "messages": [
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": json.dumps(messages, ensure_ascii=False)},
    ]}
    request = Request(url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    with urlopen(request, timeout=300) as response:
        choice = json.load(response)["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise ValueError(f"Incomplete review ({choice.get('finish_reason')})")
    feedback = (choice["message"]["content"] or "").strip() or "n/a"
    with output.open("x") as f:
        f.write(f"# Self-review by {model}\n\n{feedback}\n")
    print(output)


if __name__ == "__main__":
    try:
        main()
    except HTTPError as error:
        sys.exit(f"Model endpoint returned {error.code}: {error.read(600).decode(errors='replace')}")
    except (OSError, ValueError, KeyError, IndexError) as error:
        sys.exit(str(error))
