"""Scoped, nearest-parent .local.xsh files for interactive Xonsh sessions.

In a project's .local.xsh::

    from wes_local_config import local_abbr

    def project_name():
        return "my-project"

    local_abbr("serve", "uv run server")

Functions defined in the file are exposed automatically. The optional
``@local_function`` decorator remains available for existing configs.
"""

from __future__ import annotations

import json
import threading
import inspect
from contextvars import ContextVar
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from re import Pattern
from typing import Any, Callable, TypeVar

from wes_abbreviations import Abbreviation, ExpansionCallback, ExpansionValue
from wes_logging import get_wes_logger


_MISSING = object()
_Function = TypeVar("_Function", bound=Callable[..., Any])

log = get_wes_logger("auto_package_json")


class LocalConfigManager:
    def __init__(self, *, ctx, env, registry, execx):
        self.ctx = ctx
        self.env = env
        self.registry = registry
        self.execx = execx
        self.active_path = None
        self._loading_path = None
        self._undos = []
        self._updating = False

    @staticmethod
    def find(start):
        directory = Path(start).resolve()
        for parent in (directory, *directory.parents):
            candidate = parent / ".local.xsh"
            if candidate.is_file():
                return candidate
        return None

    def deactivate(self):
        for undo in reversed(self._undos):
            undo()
        self._undos.clear()
        self.active_path = None

    def _set_scoped(self, mapping, key, value):
        previous = mapping.get(key, _MISSING)
        mapping[key] = value

        def undo():
            if previous is _MISSING:
                mapping.pop(key, None)
            else:
                mapping[key] = previous

        self._undos.append(undo)

    def _register_function(self, function: _Function) -> _Function:
        self._set_scoped(self.ctx, function.__name__, function)
        return function

    def _register_abbr(
        self,
        trigger: str | Pattern[str],
        replacement: ExpansionValue | ExpansionCallback,
        *,
        _call_line: int,
        **options: Any,
    ) -> Abbreviation:
        options.setdefault("source_file", str(self._loading_path))
        options.setdefault("source_line", _call_line)
        abbreviation = self.registry.add(Abbreviation(trigger, replacement, **options))

        def undo():
            for index, current in enumerate(self.registry.abbreviations):
                if current is abbreviation:
                    del self.registry.abbreviations[index]
                    break

        self._undos.append(undo)
        return abbreviation

    def update(self, directory):
        if self._updating:
            return
        path = self.find(directory)
        if path == self.active_path:
            return

        self._updating = True
        try:
            self.deactivate()
            if path is None:
                return

            local_ctx = {
                "__file__": str(path),
                "__name__": "__local_config__",
                "local_function": local_function,
                "local_env": local_env,
                "local_abbr": local_abbr,
            }
            self._loading_path = path
            token = _active_manager.set(self)
            try:
                self.execx(path.read_text(), "exec", local_ctx, filename=str(path))
                for name, value in local_ctx.items():
                    if (
                        inspect.isfunction(value)
                        and value.__code__.co_filename == str(path)
                        and self.ctx.get(name, _MISSING) is not value
                    ):
                        self._set_scoped(self.ctx, name, value)
            except BaseException:
                self.deactivate()
                raise
            finally:
                _active_manager.reset(token)
                self._loading_path = None
            self.active_path = path
        finally:
            self._updating = False


_active_manager: ContextVar[LocalConfigManager | None] = ContextVar(
    "wes_local_config_manager", default=None
)


def _manager() -> LocalConfigManager:
    manager = _active_manager.get()
    if manager is None:
        raise RuntimeError("local config helpers can only be called while loading .local.xsh")
    return manager


def local_function(function: _Function) -> _Function:
    """Expose a function at the Xonsh prompt until this config unloads."""
    return _manager()._register_function(function)


def local_env(name: str, value: Any) -> None:
    """Set an environment variable until this config unloads."""
    manager = _manager()
    manager._set_scoped(manager.env, name, value)


def local_abbr(
    trigger: str | Pattern[str],
    replacement: ExpansionValue | ExpansionCallback,
    **options: Any,
) -> Abbreviation:
    """Register an abbreviation until this config unloads."""
    caller = inspect.currentframe().f_back
    try:
        call_line = caller.f_lineno
    finally:
        del caller
    return _manager()._register_abbr(
        trigger, replacement, _call_line=call_line, **options
    )



def find_package_json(start) -> Path | None:
    """Return the nearest package.json at or above start, if any."""
    directory = Path(start).expanduser().resolve()
    for parent in (directory, *directory.parents):
        candidate = parent / "package.json"
        if candidate.is_file():
            return candidate
    return None


def read_package_scripts(package_json: Path) -> dict[str, str]:
    """Return the ``scripts`` mapping of a package.json (empty on failure)."""
    try:
        return json.loads(package_json.read_text()).get("scripts", {})
    except (OSError, ValueError):
        return {}


def register_package_json_scripts(
    register_abbr: Callable[[str, str], Any], package_json: Path
) -> int:
    """Register run_<script> abbreviations via register_abbr; return the count."""
    count = 0
    for script_name in read_package_scripts(package_json):
        register_abbr(f"run_{script_name}", f"npm run {script_name}")
        count += 1
    return count


class AutoPackageJsonAbbreviations:
    """Register run_<script> abbreviations for a directory's package.json.

    Unlike :class:`wes_auto_venv.AutoVenv` (and the synchronous
    :class:`LocalConfigManager`), registration runs in a background thread so
    a prompt is never blocked waiting for file I/O. If registration lands
    after the user has already typed, the abbreviations simply are not
    available for that one prompt; the next one is fine.

    Registrations are keyed by the package.json path. Moving into a scope
    whose package.json was already registered (for example re-entering an
    earlier parent directory) restores the cached abbreviations
    synchronously; only genuinely new scopes pay the background-thread cost.
    """

    def __init__(self, registry, *, find=None):
        self.registry = registry
        self._find = find or find_package_json
        self.active_path: Path | None = None
        self._wanted: Path | None = None
        self._cache: dict[Path, list[Abbreviation]] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="auto-package-json"
        )

    def _attach(self, package_json: Path) -> None:
        """Register and cache run_<script> abbreviations for package_json."""
        abbreviations = []

        def register(trigger: str, replacement: str) -> None:
            abbreviations.append(
                self.registry.add(
                    Abbreviation(
                        trigger,
                        replacement,
                        source_file=str(package_json),
                    )
                )
            )

        register_package_json_scripts(register, package_json)
        self._cache[package_json] = abbreviations
        self.active_path = package_json
        log.debug(
            "registered package_json=%r abbreviations=%d",
            str(package_json),
            len(abbreviations),
        )

    def _detach(self) -> None:
        """Remove the abbreviations currently attached.

        The cache entry is kept so revisiting the scope restores
        synchronously; it is dropped only if the package.json is gone.
        """
        if self.active_path is None:
            return
        for abbreviation in self._cache.get(self.active_path, ()):
            for index, current in enumerate(self.registry.abbreviations):
                if current is abbreviation:
                    del self.registry.abbreviations[index]
                    break
        if not self.active_path.is_file():
            self._cache.pop(self.active_path, None)
        self.active_path = None

    def _complete(self, future) -> None:
        try:
            package_json = future.result()
        except BaseException as error:
            log.error("failed to detect package.json: %r", error)
            return
        # The user may have left the scope while we were reading package.json;
        # only attach if this registration is still the wanted scope.
        with self._lock:
            if package_json != self._wanted:
                return
            if package_json == self.active_path and package_json in self._cache:
                return
            self._detach()
            self._attach(package_json)

    def update(self, directory) -> None:
        """Attach the nearest package.json scope for directory (async when new)."""
        package_json = self._find(directory)
        self._wanted = package_json
        if package_json == self.active_path:
            return
        if package_json is None:
            self._detach()
            return
        if package_json in self._cache:
            # Previously registered in this session: restore without blocking.
            with self._lock:
                self._detach()
                self._attach(package_json)
            return
        with self._lock:
            # Mark as pending so the completion knows this scope is still wanted.
            self.active_path = package_json
            future = self._executor.submit(self._find, str(package_json.parent))
        future.add_done_callback(self._complete)
        log.debug("queued registration for package_json=%r", str(package_json))

    def deactivate(self) -> None:
        self._detach()

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
