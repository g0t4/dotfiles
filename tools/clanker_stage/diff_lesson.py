"""Feed the stage the real Git hunk, wes-diff row pairs and word highlights."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from wes.diff import git_patch
from wes.diff.side_by_side import Hunk, _diff_colors, _panels, aligned_lines, patch_sections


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


if __name__ == "__main__":
    print(json.dumps(example()))
