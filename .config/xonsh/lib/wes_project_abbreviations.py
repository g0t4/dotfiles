"""Discover project commands without executing project code on cd."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
from threading import Lock
import tomllib
from typing import Callable, Iterable

from wes_abbreviations import Abbreviation, AbbreviationRegistry
from wes_logging import get_wes_logger

log = get_wes_logger("project_abbreviations")


@dataclass(frozen=True)
class Source:
    filenames: tuple[str, ...]
    prefix: str
    command: str | Callable[[Path, Path], str]
    load: Callable[[Path], tuple[Iterable[str], bool]]


def _script_names(section):
    scripts = section.get("scripts") if isinstance(section, dict) else None
    if isinstance(scripts, dict):
        yield from (key for key, value in scripts.items() if isinstance(value, str))


def npm_scripts(text):
    return _script_names(json.loads(text))


def python_scripts(text):
    return _script_names(tomllib.loads(text).get("project"))


def make_targets(text):
    # Never invoke make for discovery. Even a dry run can execute $(shell ...).
    for line in text.replace("\\\n", " ").splitlines():
        if line.startswith("\t"):
            continue
        head, colon, tail = line.partition("#")[0].partition(":")
        if not colon or tail.startswith(("=", ":=")):
            continue
        if head.strip() == ".PHONY":
            yield from tail.split()
        elif re.fullmatch(r"[ A-Za-z0-9_./-]+", head):
            yield from head.split()


def make_command(directory, path):
    # make doesn't search parent directories. Only emit literal '..' segments.
    depth = len(directory.relative_to(path.parent).parts)
    return "make -C " + "/".join([".."] * depth) if depth else "make"


def from_text(names):
    """Most formats only expose commands from the nearest file."""

    def load(path):
        return names(path.read_text(encoding="utf-8")), False

    return load


def just_recipes(path):
    # Ask Just to parse its own syntax, including imports. Dumping the AST
    # does not run recipes or evaluate backtick assignments.
    result = subprocess.run(
        ["just", "--justfile", str(path), "--dump", "--dump-format", "json"],
        cwd=path.parent,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=2,
    )
    data = json.loads(result.stdout)
    names = [name for name, recipe in data["recipes"].items() if not recipe["private"]]
    names.extend(
        name
        for name, alias in data["aliases"].items()
        if not name.startswith("_") and "private" not in alias["attributes"]
    )
    return names, data["settings"]["fallback"]


SOURCES = (
    Source(("package.json",), "run_", "npm run", from_text(npm_scripts)),
    Source(("pyproject.toml",), "py_", "uv run", from_text(python_scripts)),
    Source(
        ("GNUmakefile", "makefile", "Makefile"),
        "make_",
        make_command,
        from_text(make_targets),
    ),
    Source(
        ("justfile", "Justfile", ".justfile", ".Justfile"),
        "just_",
        "just",
        just_recipes,
    ),
)


def _parse(source, path, mtime_ns, size, inode):
    names, fallback = source.load(path)
    # Only interpolate simple literal arguments into editable shell commands.
    return tuple(
        name for name in names if re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:/-]*", name)
    ), fallback


def discover(
    directory: Path, sources=SOURCES, parse=_parse
) -> tuple[Abbreviation, ...]:
    directory = directory.resolve()
    entries = {}
    for source in sources:
        for parent in (directory, *directory.parents):
            path = next(
                (
                    parent / name
                    for name in source.filenames
                    if (parent / name).is_file()
                ),
                None,
            )
            if path is None:
                continue
            try:
                stat = path.stat()
                names, fallback = parse(
                    source, path, stat.st_mtime_ns, stat.st_size, stat.st_ino
                )
            except (OSError, ValueError, subprocess.SubprocessError, KeyError) as error:
                log.debug("Cannot read %s: %s", path, error)
                break
            command = source.command
            if callable(command):
                command = command(directory, path)
            for name in names:
                trigger = source.prefix + name
                if trigger not in entries:
                    entries[trigger] = Abbreviation(
                        trigger, f"{command} {name}", source_file=str(path)
                    )
            if not fallback:
                break
    return tuple(entries.values())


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
