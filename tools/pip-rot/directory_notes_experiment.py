"""Measure idle notes reloads in a real FileTab without writing to the watched tree."""
import argparse
from collections import Counter
import os
from pathlib import Path
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import media
from pip_rot import FileTab


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="""Examples:
  Check an idle directory
    .venv/bin/python directory_notes_experiment.py ~/Movies
  Include a nested video directory
    .venv/bin/python directory_notes_experiment.py ~/Movies course/takes
""", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('directory', type=Path)
    parser.add_argument('expand', type=Path, nargs='?')
    args = parser.parse_args()
    root = args.directory.absolute()
    target = (root / args.expand).absolute() if args.expand else root
    if not target.is_dir() or not target.is_relative_to(root) or '..' in target.parts:
        parser.error('Choose an existing directory and optionally a subdirectory within it.')

    app = QApplication([])
    counts = Counter()
    original = media.take_review

    def review(path):
        counts['reviews'] += 1
        return original(path)

    media.take_review = review
    cache = media.DurationCache()
    cache.executable = None
    tab = FileTab(root, cache)
    notes = tab.tree.notes
    notes.timer.timeout.connect(lambda: counts.update(['reloads']))
    notes.watcher.directoryChanged.connect(lambda _: counts.update(['directoryChanged']))
    tab.model.dataChanged.connect(lambda *_: counts.update(['dataChanged']))
    tab.resize(950, 640)
    tab.show()
    path = root
    for part in target.relative_to(root).parts:
        path /= part
        tab.tree.expand(tab.model.index(str(path)))
    QTest.qWait(1500)
    if str(target) not in notes.watcher.directories():
        parser.error('Target directory was not watched. Check the path and expansion.')
    for _ in range(4):
        counts.clear()
        start, cpu = time.monotonic(), time.process_time()
        QTest.qWait(1000)
        usage = 100 * (time.process_time() - cpu) / (time.monotonic() - start)
        print(f'App CPU {usage:.1f}%  {dict(counts) or "quiet"}')
    tab.close()
    app.processEvents()


if __name__ == '__main__':
    main()
