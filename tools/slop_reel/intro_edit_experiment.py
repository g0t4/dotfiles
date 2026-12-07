"""Ask Gemma for an intro edit list from two WhisperX transcripts."""

import argparse
import json
import os
from pathlib import Path

from usable_take_experiment import request, whisperx_transcript

PROMPT = """You are editing an intro for a hypothetical project about the material
in these recordings. Propose an ordered edit list using the supplied speech.
Choose the clips and order that make the opening clearest. You may use either
or both sources, and may join material across sources if it plays naturally
as one thought. Judge the assembled intro as a whole. Use the supplied source
timestamps in seconds. Return a JSON object with an "edits" array containing
"source" (A or B), numeric "in" and "out" times, "speech", and "reason" for
each edit. Also include an "omissions" array explaining meaningful passages
you left out and a "joins_to_review" array for joins worth previewing."""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_a", type=Path, help="WhisperX JSON for source A")
    parser.add_argument("clip_b", type=Path, help="WhisperX JSON for source B")
    parser.add_argument(
        "--review-joins",
        action="store_true",
        help="ask Gemma to review and revise its first pass",
    )
    parser.add_argument("--brief", help="optional editor notes about the sources")
    args = parser.parse_args()

    transcripts = {
        "A": whisperx_transcript(args.clip_a),
        "B": whisperx_transcript(args.clip_b),
    }
    sections = [PROMPT]
    if args.brief:
        sections.append(f"Editor notes: {args.brief}")
    sections.extend(f"Source {key}\n{text}" for key, text in transcripts.items())
    prompt = "\n\n".join(sections)
    base_url = os.environ.get(
        "SLOP_REEL_BASE_URL", "http://build21.lan:8011/v1"
    ).rstrip("/")
    model = (
        os.environ.get("SLOP_REEL_MODEL")
        or request(base_url, "models")["data"][0]["id"]
    )
    settings = {
        "temperature": 0.2,
        "seed": 0,
        "max_tokens": 1536,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_object"},
    }
    messages = [{"role": "user", "content": prompt}]
    response = request(
        base_url, "chat/completions", {"model": model, **settings, "messages": messages}
    )
    result = {
        "model": model,
        "settings": settings,
        "prompt": prompt,
        "response": response,
    }
    if args.review_joins:
        review = (
            "Read the selected speech aloud in edit order. Check whether each join "
            "completes a thought and whether it repeats an idea the viewer just heard. "
            "Check the opening and ending too. Revise the edit list where needed and "
            "return the same JSON format."
        )
        messages.extend(
            [
                {
                    "role": "assistant",
                    "content": response["choices"][0]["message"]["content"],
                },
                {"role": "user", "content": review},
            ]
        )
        result["review_prompt"] = review
        result["review_response"] = request(
            base_url,
            "chat/completions",
            {"model": model, **settings, "messages": messages},
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
