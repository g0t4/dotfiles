"""Hot reload for Clanker Mode itself, between turns only.

Re-executes the loaded Clanker package modules in place so edits on disk take
effect on the next turn. Live state survives because it lives on the Xonsh
object (session, profile), not in reloaded module globals. A failed reload
restores the previous module contents so earlier behavior stays usable.
"""

import os
import sys
import traceback
from pathlib import Path


def package_dir() -> Path:
    """Directory of the currently loaded implementation of this module.

    Reload re-executes in place, so follow the module object rather than a
    captured constant.
    """
    file = getattr(sys.modules.get(__name__), "__file__", None)
    return Path(file).resolve().parent if file else Path(__file__).resolve().parent


def is_clanker_module(module) -> bool:
    """True when the module object lives in the Clanker package directory."""
    file = getattr(module, "__file__", None)
    return bool(file) and Path(file).resolve().parent == package_dir()


def clanker_modules():
    """Every loaded Clanker package module, sorted by name."""
    return sorted(
        name for name, module in list(sys.modules.items())
        if name.startswith("clanker_") and is_clanker_module(module)
    )


def top_level_imports(source):
    """Names imported by real top-level import statements.

    Mentions in comments, strings and function or class bodies do not bind
    anything at module execution time, so they do not constrain reload
    order. Module-level control flow (if/try/with) still counts.
    """
    import ast

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    found = set()
    stack = list(tree.body)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
        elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
            for field in ("body", "orelse", "finalbody"):
                stack.extend(getattr(node, field, []) or [])
    return found


def source_file(name):
    """On-disk source path for a module name, or None when it has none.

    Always consults sys.modules: after a reload the module object's __file__
    may point at a different checkout (tests import from a disposable copy),
    and the source actually executed comes from sys.path, which is what a
    fresh import follows.
    """
    module = sys.modules.get(name)
    file = getattr(module, "__file__", None)
    return file and str(Path(file)) or None


def dependency_order(names):
    """Order modules so imported modules reload before importers.

    Without this, an importer keeps stale references to pre-reload functions
    it bound with `from module import name`. Only real top-level imports
    count; cyclic groups keep their original relative order.
    """
    sources = {}
    for name in names:
        try:
            file = source_file(name)
            sources[name] = Path(file).read_text(encoding="utf-8") if file else ""
        except (OSError, TypeError):
            sources[name] = ""
    edges = {
        name: [
            other for other in names
            if other != name and other in top_level_imports(sources[name])
        ]
        for name in names
    }
    order, remaining = [], list(names)
    while remaining:
        ready = [
            name for name in remaining
            if all(dependency not in remaining for dependency in edges[name])
        ]
        if not ready:
            order.extend(remaining)  # cycle: keep the original relative order
            break
        for name in sorted(ready):
            order.append(name)
            remaining.remove(name)
    return order


def reload_modules(names):
    """Re-execute modules in the given order; restore snapshots on failure.

    Each module's namespace is mutated in place, so it is snapshotted first.
    On any error the remaining modules are still attempted, then every
    snapshot is restored and the first error is raised, leaving the previous
    working behavior intact.

    The guard runs before any mutation: a direct reload_modules() call during
    an active turn is refused, not just the user-facing entry points.

    Source content is executed directly instead of importlib.reload: a source
    edit within the same second and at the same size leaves the cached .pyc
    appearing current, so the stat-based cache check could serve stale code.
    These modules are source-only, so plain exec(compile(...)) is enough.
    """
    session = locate_session()
    if session is not None and session.active:
        raise RuntimeError("Cannot reload Clanker during an active turn")
    snapshots = {}
    failed = None
    for name in names:
        module = sys.modules.get(name)
        if module is None or not is_clanker_module(module):
            continue
        snapshots.setdefault(name, dict(vars(module)))
        try:
            file = source_file(name)
            if not file:
                raise ImportError(f"module {name!r} has no source file")
            exec(  # noqa: S102 - hot reload executes our own package source
                compile(Path(file).read_bytes(), str(file), "exec", dont_inherit=True),
                vars(module),
            )
        except BaseException as error:
            if failed is None:
                failed = error
    if failed is not None:
        for name, saved in snapshots.items():
            module = sys.modules.get(name)
            if module is None:
                continue
            module.__dict__.clear()
            module.__dict__.update(saved)
        raise failed
    return names


def error_report(error) -> str:
    return "".join(traceback.format_exception_only(type(error), error)).strip()


def locate_session(xsh=None, trace_dir=None):
    """Return the shell's existing Clanker session, or None when unprovable.

    Defaults to the real XSH. Only an already-attached session proves this
    is a Clanker shell between turns; a shell that never ran a turn (or an
    injected test shell without the attribute) cannot be proven idle, so the
    caller refuses before mutating anything instead of creating a session
    just to satisfy the check. Ownership and pid are validated exactly as
    get_session does, but no session is ever created here.
    """
    if xsh is None:
        try:
            from xonsh.built_ins import XSH as xsh
        except ImportError:
            return None
    session = getattr(xsh, "_clanker_mode_session", None)
    if session is None:
        return None
    if (
        getattr(session, "owner_ctx", None) is not xsh.ctx
        or session.pid != os.getpid()
    ):
        return None
    return session


def session_is_idle(session):
    """True only for a real Session that reports itself between turns."""
    return session is not None and not getattr(session, "active", False)


def reload_clanker(xsh=None, trace_dir=None):
    """Hot reload the Clanker package between turns; return (reloaded, error).

    Defaults to the real Xonsh shell so the between-turn rule is enforced
    through its live session. Refuses while a Clanker turn is active, and
    also when no session can be located, because the rule cannot be proven.
    Tests pass their injected shell explicitly via trace_dir.
    """
    session = locate_session(xsh, trace_dir)
    if session is None:
        raise RuntimeError(
            "Cannot verify the shell is idle: no Clanker session found; "
            "pass xsh (or run from the live shell)"
        )
    if not session_is_idle(session):
        raise RuntimeError("Cannot reload Clanker during an active turn")
    names = dependency_order(clanker_modules())
    try:
        reload_modules(names)
    except BaseException as error:
        return names, f"{type(error).__name__}: {error_report(error)}"
    return names, None


def reload_clanker_command(xsh, trace_dir=None, *, stdout=None, stderr=None):
    """User-facing /reload handler. Prints the outcome; returns exit status."""
    names, error = reload_clanker(xsh, trace_dir)
    if error:
        print(
            f"Clanker reload failed; previous code restored.\n{error}",
            file=stderr or sys.stderr,
        )
        return 1
    print(
        f"Reloaded {len(names)} Clanker modules (PID {os.getpid()}): "
        f"{', '.join(names)}",
        file=stdout or sys.stdout,
    )
    return 0
