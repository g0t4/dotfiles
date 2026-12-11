"""Cached AI judgment of explicit instructions to discard a recorded take."""

import json
import os
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen

from word_alignment import aligned_transcript

CLASSIFIER_VERSION = "take-review-v1"
PROMPT = """You are conservatively classifying a raw video take from its timestamped
transcript. Decide whether the speaker explicitly says the entire take should be
scrapped, nuked, deleted, discarded, or not used. Complaints, mistakes, restarts,
and criticism are not enough unless they communicate an intent to reject the whole
take. Return JSON only with: status (scrap, keep, or uncertain), confidence (0 to
1), reason (one short sentence), and evidence (an exact short transcript excerpt).

Transcript:
"""


@dataclass(frozen=True)
class TakeReview:
    status: str
    confidence: float
    reason: str
    evidence: str
    model: str


def source_key(path):
    path = Path(path).resolve()
    info = path.stat()
    return sha256(
        f"{path}\0{info.st_size}\0{info.st_mtime_ns}".encode()
    ).hexdigest()


def cache_path(path, cache_dir=None):
    root = Path(
        cache_dir
        or Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        / "g0t4"
        / "media-metadata"
    )
    return root / source_key(path) / f"{CLASSIFIER_VERSION}.json"


def cached_review(path, cache_dir=None):
    cached = cache_path(path, cache_dir)
    return TakeReview(**json.loads(cached.read_text())) if cached.is_file() else None


def timestamped_transcript(path):
    data = json.loads(path.read_text())
    return "\n".join(
        f"[{segment['start']:.2f}–{segment['end']:.2f}s] {segment['text'].strip()}"
        for segment in data.get("segments", [])
        if segment.get("text", "").strip()
    )


def request_json(base_url, route, payload=None):
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("SLOP_REEL_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(
        Request(f"{base_url.rstrip('/')}/{route}", data, headers), timeout=120
    ) as response:
        return json.load(response)


def classify(transcript, requester=request_json):
    base_url = os.getenv("SLOP_REEL_BASE_URL", "http://build21.lan:8011/v1")
    model = os.getenv("SLOP_REEL_MODEL") or requester(base_url, "models")["data"][0][
        "id"
    ]
    response = requester(
        base_url,
        "chat/completions",
        {
            "model": model,
            "temperature": 0,
            "seed": 0,
            "max_tokens": 300,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": PROMPT + transcript}],
        },
    )
    answer = json.loads(response["choices"][0]["message"]["content"])
    status = answer.get("status")
    if status not in ("scrap", "keep", "uncertain"):
        raise ValueError(f"Unexpected take-review status: {status!r}")
    return TakeReview(
        status,
        max(0.0, min(1.0, float(answer.get("confidence", 0)))),
        str(answer.get("reason", "")),
        str(answer.get("evidence", "")),
        model,
    )


def review(path, commands, cache_dir=None, requester=request_json):
    if cached := cached_review(path, cache_dir):
        return cached
    transcript = timestamped_transcript(aligned_transcript(path, commands))
    result = classify(transcript, requester)
    cached = cache_path(path, cache_dir)
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps(asdict(result), indent=2))
    return result
