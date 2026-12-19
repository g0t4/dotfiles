"""Feed the stage the real Git hunk, wes-diff row pairs and word highlights."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from wes.diff import git_patch
from wes.diff.catalog import BUILTIN_CASES
from wes.diff.side_by_side import (
    Hunk, _diff_colors, _panels, aligned_lines, patch_sections, render_side_by_side,
)


def example():
    before = "def run():\n    load()\n    retries = 2\n    send()\n    close()\n"
    after = before.replace("    load()", "    log()\n    load()").replace("= 2", "= 5")
    with TemporaryDirectory() as folder:
        paths = [Path(folder) / name for name in ("old.py", "new.py")]
        for path, text in zip(paths, (before, after)):
            path.write_text(text)
        patch = git_patch(paths).decode()
    hunk, = (part for part in patch_sections(patch) if isinstance(part, Hunk))
    first = min(line.patch_row for line in hunk.old + hunk.new)
    colors = _diff_colors()
    tiles = []
    for row, pair in enumerate(aligned_lines(hunk)):
        panels = _panels(*pair, colors, word_diff=True)
        for side, line in enumerate(pair):
            if line is None:
                continue
            tiles.append(dict(side=side, number=line.number, text=line.text, row=row,
                              patch=line.patch_row - first, mark=patch.splitlines()[line.patch_row][0],
                              spans=[[s.start, s.end] for s in panels[side].spans]))
    return tiles


def single_hunk(patch):
    hunk, = (part for part in patch_sections(patch.decode()) if isinstance(part, Hunk))
    return hunk


def comparison(old, new, visible=None):
    """Record Git context pairs before the side-by-side renderer re-aligns them."""
    runs = []
    rendered = []
    with TemporaryDirectory() as folder:
        paths = [Path(folder) / name for name in ("old.py", "new.py")]
        for path, lines in zip(paths, (old, new)):
            path.write_text("\n".join(lines) + "\n")
        for algorithm in ("myers", "patience", "histogram"):
            patch = git_patch(paths, algorithm=algorithm)
            hunks = [h for h in patch_sections(patch.decode()) if isinstance(h, Hunk)]
            pairs, aligned = [], []
            # Omitted context still matches in Git, but disappears from -y.
            # All examples have lines on both sides of every hunk.
            old_start = new_start = 1
            for hunk in hunks:
                gap = hunk.old[0].number - old_start
                assert gap == hunk.new[0].number - new_start
                pairs.extend([old_start+i, new_start+i] for i in range(gap))
                new_rows = {line.patch_row: line.number for line in hunk.new}
                pairs.extend([line.number, new_rows[line.patch_row]]
                             for line in hunk.old if line.patch_row in new_rows)
                aligned.extend([left.number, right.number] for left, right in aligned_lines(hunk)
                               if left and right and left.text.lstrip() == right.text.lstrip())
                old_start, new_start = hunk.old[-1].number + 1, hunk.new[-1].number + 1
            pairs.extend([i, new_start+i-old_start] for i in range(old_start, len(old)+1))
            runs.append(dict(name=algorithm.title(), pairs=pairs, aligned=aligned, hunks=len(hunks)))
            rendered.append(render_side_by_side(patch, width=120, labels=("old", "new")))
    return dict(old=old, new=new, runs=runs, same=len(set(rendered)) == 1,
                visible=visible or list(range(1, len(old)+1)))


def comparisons():
    fixture = single_hunk((BUILTIN_CASES / "indent-grouped" / "input.patch").read_bytes())
    return [
        comparison(["save()", "tick()", "tick()"], ["tick()", "tick()", "save()"]),
        comparison(list("ABCDA"), list("ACABD")),
        comparison([l.text for l in fixture.old], [l.text for l in fixture.new],
                   [l.number for l in fixture.old if l.text.strip() in ("else:", "return 1")]),
        comparison(["save()"] + ["tick()"]*7, ["tick()"]*7 + ["save()"]),
    ]


if __name__ == "__main__":
    print(json.dumps(comparisons() if sys.argv[1:] == ["compare"] else example()))
