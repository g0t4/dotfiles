"""Discover project commands without executing project code on cd."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
from threading import Lock
from typing import Callable, Iterable

from wes_abbreviations import Abbreviation, AbbreviationRegistry
from wes_logging import get_wes_logger

log = get_wes_logger("project_abbreviations")


@dataclass(frozen=True)
class Source:
    filenames: tuple[str, ...]
    prefix: str
    command: str
    names: Callable[[str], Iterable[str]]


def npm_scripts(text):
    data = json.loads(text)
    scripts = data.get("scripts") if isinstance(data, dict) else None
    if isinstance(scripts, dict):
        yield from (key for key, value in scripts.items() if isinstance(value, str))


SOURCES = (Source(("package.json",), "run_", "npm run", npm_scripts),)


def _parse(source, path, mtime_ns, size, inode):
    # Only interpolate simple literal arguments into editable shell commands.
    return tuple(
        dict.fromkeys(
            name
            for name in source.names(path.read_text(encoding="utf-8"))
            if re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:/-]*", name)
        )
    )


def discover(
    directory: Path, sources=SOURCES, parse=_parse
) -> tuple[Abbreviation, ...]:
    directory = directory.resolve()
    entries = []
    for source in sources:
        path = next(
            (
                parent / name
                for parent in (directory, *directory.parents)
                for name in source.filenames
                if (parent / name).is_file()
            ),
            None,
        )
        if path is None:
            continue
        try:
            stat = path.stat()
            names = parse(source, path, stat.st_mtime_ns, stat.st_size, stat.st_ino)
        except (OSError, ValueError) as error:
            log.debug("Cannot read %s: %s", path, error)
            continue
        for name in names:
            entries.append(
                Abbreviation(
                    source.prefix + name,
                    f"{source.command} {name}",
                    source_file=str(path),
                )
            )
    return tuple(entries)


class ProjectAbbreviations:
    """Publish only the latest cd, including when the user goes A -> B -> A."""

    def __init__(self, registry: AbbreviationRegistry, sources=SOURCES):
        self.registry = registry
        self.sources = sources
        self._parse = lru_cache(maxsize=128)(_parse)
        self._worker = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="project-abbr"
        )
        self._lock = Lock()
        self._cache = OrderedDict()
        self._generation = 0
        self.pending = None

    def _invalidate(self):
        self._generation += 1
        if self.pending:
            self.pending.cancel()

    def update(self, directory):
        # Xonsh supplies absolute paths. Capture relative paths before cwd changes.
        directory = Path(directory).absolute()
        with self._lock:
            self._invalidate()
            self.registry.project = self._cache.get(directory, ())
            self.pending = self._worker.submit(
                self._refresh, directory, self._generation, self._parse
            )
            return self.pending

    def _refresh(self, directory, generation, parse):
        try:
            entries = discover(directory, self.sources, parse)
        except Exception:
            log.exception("Project discovery failed for %s", directory)
            entries = ()
        with self._lock:
            if generation != self._generation:
                return
            self.registry.project = entries
            self._cache[directory] = entries
            self._cache.move_to_end(directory)
            if len(self._cache) > 64:
                self._cache.popitem(last=False)

    def flush(self):
        with self._lock:
            self._invalidate()
            self.registry.project = ()
            self._cache.clear()
            # In-flight reads can only populate the retired cache.
            self._parse = lru_cache(maxsize=128)(_parse)

    def shutdown(self):
        self.flush()
        self._worker.shutdown(wait=False, cancel_futures=True)
