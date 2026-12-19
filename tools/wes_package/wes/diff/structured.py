"""Machine-readable Git patch rows, Wes alignment and source annotations."""

import json
import subprocess

from .side_by_side import Hunk, aligned_lines, patch_sections, word_spans


def analyze_patch(patch: bytes, *, heading=None, syntax=True, word_diff=True):
    text = patch.decode("utf-8", errors="replace")
    hunks = []
    for hunk in patch_sections(text, syntax=syntax):
        if not isinstance(hunk, Hunk):
            continue
        # Shared patch rows are Git context, even if Wes pairs them differently.
        git_rows = {}
        for side, lines in (("old", hunk.old), ("new", hunk.new)):
            for line in lines:
                row = git_rows.setdefault(line.patch_row, dict(patch_row=line.patch_row, old=None, new=None))
                row[side] = line.number
        aligned = []
        for old, new in aligned_lines(hunk):
            kind = ("insert" if old is None else "delete" if new is None else
                    "equal" if old.text == new.text else "replace")
            spans = word_spans(old.text, new.text) if word_diff and kind == "replace" else ([], [])
            aligned.append(dict(kind=kind,
                                old=dict(vars(old), word_spans=spans[0]) if old else None,
                                new=dict(vars(new), word_spans=spans[1]) if new else None))
        hunks.append(dict(header=hunk.header, old_path=hunk.old_path, new_path=hunk.new_path,
                          git_rows=[git_rows[i] for i in sorted(git_rows)], aligned=aligned))
    return dict(heading=heading, patch=text, hunks=hunks)


def render_json(patches, *, algorithm, generated, syntax, word_diff, function_context, labels=None):
    if generated and algorithm is None:
        config = subprocess.run(["git", "config", "--get", "diff.algorithm"], capture_output=True)
        algorithm = config.stdout.decode().strip().lower() or "myers"
        if algorithm == "default":
            algorithm = "myers"
    settings = dict(algorithm=algorithm, alignment="SequenceMatcher", syntax=syntax,
                    word_diff=word_diff, function_context=function_context if generated else None)
    result = dict(version=1, settings=settings, labels=labels, patches=[
        analyze_patch(patch, heading=heading, syntax=syntax, word_diff=word_diff)
        for heading, patch in patches
    ])
    return (json.dumps(result, ensure_ascii=False) + "\n").encode()
