"""Feed the stage the real Git hunk, wes-diff row pairs and word highlights."""
import json
import sys
import subprocess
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
    return diff_tiles(before, after)


def diff_tiles(before, after):
    with TemporaryDirectory() as folder:
        paths = [Path(folder) / name for name in ("old.py", "new.py")]
        for path, text in zip(paths, (before, after)):
            path.write_text(text)
        patch = git_patch(paths).decode()
    if not patch:
        return []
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


def source_view(before, after):
    """Overlay the existing diff lesson's new-side word spans on wes.syntax tokens."""
    from wes.syntax import syntax

    changes = {tile["number"]: tile["spans"] for tile in diff_tiles(before, after)
               if tile["side"] == 1}
    highlighted = syntax(after).highlight(after)
    lines = []
    offset = 0
    for number, text in enumerate(after.splitlines(), 1):
        tokens = []
        for span in highlighted.spans:
            start = max(0, span.start - offset)
            end = min(len(text), span.end - offset)
            if start < end and text[start:end].strip() and not isinstance(span.style, str):
                color = span.style.color.get_truecolor()
                tokens.append(dict(column=start, text=text[start:end], rgb=list(color)))
        lines.append(dict(tokens=tokens, changes=changes.get(number, [])))
        offset += len(text) + 1
    return lines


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


def letters():
    return comparison(list("ABCDA"), list("ACABD"))


def comparisons():
    fixture = single_hunk((BUILTIN_CASES / "indent-grouped" / "input.patch").read_bytes())
    return [
        comparison(["save()", "tick()", "tick()"], ["tick()", "tick()", "save()"]),
        letters(),
        comparison([l.text for l in fixture.old], [l.text for l in fixture.new],
                   [l.number for l in fixture.old if l.text.strip() in ("else:", "return 1")]),
        comparison(["save()"] + ["tick()"]*7, ["tick()"]*7 + ["save()"]),
    ]


def edit_waves(old, new):
    """One-way Myers teaching model. Git can also search from the other end."""
    reach = {1: 0}
    waves = []
    for cost in range(len(old) + len(new) + 1):
        edges = []
        for k in range(-cost, cost+1, 2):
            down = k == -cost or (k != cost and reach.get(k-1, -1) < reach.get(k+1, -1))
            x = reach.get(k+1 if down else k-1, -1)
            if x < 0:
                continue
            y = x-k
            if cost:
                if not down:
                    x += 1
                    y += 1
                if x > len(old) or y > len(new):
                    reach.pop(k, None)
                    continue
                edges.append([x-int(not down), y-int(down), x, y])
            while x < len(old) and y < len(new) and old[x] == new[y]:
                edges.append([x, y, x+1, y+1])
                x += 1
                y += 1
            reach[k] = x
            if (x, y) == (len(old), len(new)):
                return [*waves, edges]
        waves.append(edges)


def algorithms():
    sample = letters()
    here = Path(__file__).resolve().parent
    sibling = here.parents[2] / "devtools.nvim"
    probe = subprocess.check_output([
        "nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n", "-l",
        str(here / "algorithm_probe.lua"), str(sibling),
    ])
    sample["lua"] = json.loads(probe)
    sample["waves"] = edit_waves(sample["old"], sample["new"])
    return sample


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "diff"
    if command == "seegit":
        print(json.dumps(source_view(*sys.argv[2:])))
    else:
        print(json.dumps({"compare": comparisons, "diff": example, "algorithms": algorithms}[command]()))
