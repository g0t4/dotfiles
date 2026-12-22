"""Opt-in comparison of named Python definitions across complete snapshots."""

import ast
from copy import copy
from collections import defaultdict
from dataclasses import dataclass
from difflib import unified_diff
from io import BytesIO
import os
import subprocess
from pathlib import Path
import tokenize

from .revisions import _git, _resolve


@dataclass(eq=False)
class Definition:
    path: str
    line: int
    name: str
    kind: str
    source: str
    header: str
    body: str
    decorators: tuple[str, ...]

    @property
    def location(self):
        return f"{self.path}:{self.line}"


def parse(path, data):
    encoding, _ = tokenize.detect_encoding(BytesIO(data).readline)
    text = data.decode(encoding)
    lines = text.split("\n")
    tree = ast.parse(text)
    definitions = []
    outside = []

    def collect(nodes, prefix=""):
        for node in nodes:
            decorators = ()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                kind = "class" if isinstance(node, ast.ClassDef) else "def"
                name = prefix + node.name
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                # Children get their own rows. Keep nested function edits in the
                # enclosing function too, since extraction changes its implementation.
                children = node.body
                if kind == "class":
                    children = [
                        c
                        for c in children
                        if not isinstance(
                            c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                        )
                    ]
                body = ast.dump(ast.Module(body=children, type_ignores=[]))
                declaration = copy(node)
                decorators = tuple(map(ast.dump, node.decorator_list))
                declaration.decorator_list = []
                declaration.body = []
                declaration.name = "_"
                header = ast.dump(declaration)
            elif not prefix and isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                if len(targets) != 1 or not isinstance(targets[0], ast.Name):
                    outside.append(ast.dump(node))
                    continue
                kind, name, start = "value", targets[0].id, node.lineno
                header = (
                    ast.dump(node.annotation) if isinstance(node, ast.AnnAssign) else ""
                )
                body = ast.dump(node.value) if node.value else ""
            else:
                if not prefix:
                    outside.append(ast.dump(node))
                continue
            source = "\n".join(lines[start - 1 : node.end_lineno])
            definitions.append(
                Definition(path, start, name, kind, source, header, body, decorators)
            )
            if kind in ("def", "class"):
                collect(node.body, name + ".")

    collect(tree.body)
    return sorted(definitions, key=lambda d: d.line), outside


def match(old, new):
    left, right = set(old), set(new)
    pairs = {}
    # Only pair unique candidates. Prefer local identities, then exact moves,
    # then name-preserving edits, then possible renames of identical functions.
    for key in (
        lambda d: (d.kind, d.path, d.name),
        lambda d: (d.kind, d.name, d.header, d.body, d.decorators),
        lambda d: (d.kind, d.name),
        lambda d: (d.kind, d.header, d.body, d.decorators) if d.kind == "def" else None,
    ):
        indices = []
        for side in (left, right):
            index = defaultdict(list)
            for d in side:
                index[key(d)].append(d)
            indices.append(index)
        a, b = indices
        for k in a.keys() & b.keys():
            if k is None or len(a[k]) != 1 or len(b[k]) != 1:
                continue
            x, y = a[k][0], b[k][0]
            left.remove(x)
            right.remove(y)
            pairs[x] = y
    return pairs, right


def reordered(pairs):
    # A line shift alone is not a reorder. Flag both participants in an inversion.
    groups = defaultdict(list)
    for x, y in pairs.items():
        if x.name == y.name:
            groups[x.path, y.path, x.name.rpartition(".")[0]].append(x)
    result = set()
    for group in groups.values():
        order = sorted(group, key=lambda d: d.line)
        for seq, sign in ((order, 1), (reversed(order), -1)):
            peak = float("-inf")
            for x in seq:
                pos = sign * pairs[x].line
                if pos < peak:
                    result.add(x)
                peak = max(peak, pos)
    return result


def git_files(args):
    revisions = []
    if args.staged:
        revisions = ["--cached"]
    elif args.ref is not None:
        a, dots, b = args.ref.partition("..")
        if dots:
            if b.startswith(".") or ".." in b:
                raise ValueError("use a two-dot range")
            revisions = [_resolve(a or "HEAD"), _resolve(b or "HEAD")]
        else:
            commit = _resolve(a)
            parents = _git("rev-list", "--parents", "-n1", commit).split()
            base = (
                parents[1].decode()
                if len(parents) > 1
                else subprocess.check_output(
                    ["git", "hash-object", "-t", "tree", "--stdin"], input=b""
                )
                .decode()
                .strip()
            )
            revisions = [base, commit]
    root = Path(os.fsdecode(_git("rev-parse", "--show-toplevel").rstrip(b"\n")))
    raw = _git(
        "diff",
        "--raw",
        "--no-abbrev",
        "--no-relative",
        "--no-renames",
        "--no-ext-diff",
        "-z",
        *revisions,
        "--",
        *args.paths,
    )
    entries = iter(raw.split(b"\0")[:-1])
    for meta, filename in zip(entries, entries, strict=True):
        path = os.fsdecode(filename)
        if not path.endswith((".py", ".pyi")):
            continue
        m, n, a, b, status = meta[1:].decode().split()
        if status == "U" or any(
            mode not in ("000000", "100644", "100755") for mode in (m, n)
        ):
            raise ValueError(f"unsupported or unmerged file {path!r}")

        def read(mode, oid):
            if mode == "000000":
                return None
            if not oid.strip("0"):
                return (root / path).read_bytes()
            return _git("cat-file", "blob", oid)

        yield path, path, read(m, a), read(n, b)


def disk_files(paths):
    a, b = map(Path, paths)
    if a.is_file() and b.is_file():
        yield str(a), str(b), a.read_bytes(), b.read_bytes()
        return
    if not a.is_dir() or not b.is_dir():
        raise ValueError("compare two files or two directories")

    def files(root):
        return {
            p.relative_to(root): p
            for p in root.rglob("*")
            if p.suffix in (".py", ".pyi") and not p.is_symlink() and p.is_file()
        }

    left, right = files(a), files(b)
    for path in sorted(left.keys() | right.keys()):
        yield (
            str(path),
            str(path),
            left[path].read_bytes() if path in left else None,
            right[path].read_bytes() if path in right else None,
        )


def compare(args, render):
    direct = (
        not (args.staged or args.worktree or args.ref is not None)
        and len(args.paths) == 2
    )
    files = disk_files(args.paths) if direct else git_files(args)
    old, new, notes = [], [], []
    for a, b, left, right in files:
        if left == right:
            continue
        try:
            xs, other_a = parse(a, left) if left is not None else ([], [])
            ys, other_b = parse(b, right) if right is not None else ([], [])
        except (SyntaxError, UnicodeError, ValueError, RecursionError) as exc:
            notes.append(f"skipped {a!r} / {b!r} ({type(exc).__name__})")
            continue
        if other_a != other_b:
            notes.append(f"outside definitions · {b!r}")
        old.extend(xs)
        new.extend(ys)
    pairs, added = match(old, new)
    flipped = reordered(pairs)
    rows = []
    moves = defaultdict(list)
    named_pair = direct and Path(args.paths[0]).is_file()
    details = []
    unchanged = 0
    for x in old:
        y = pairs.get(x)
        if not y:
            rows.append(f"removed  {x.kind} {x.name}  {x.location}")
            continue
        tags = []
        if x.path != y.path and not named_pair:
            tags.append("moved")
        if x.name != y.name:
            tags.append("possible rename")
        if x in flipped:
            tags.append("reordered")
        if x.decorators != y.decorators:
            tags.append("decorators")
        if x.header != y.header:
            tags.append("signature" if x.kind == "def" else "declaration")
        if x.body != y.body:
            tags.append("body" if x.kind != "value" else "edited")
        if x.source != y.source and not tags and x.kind != "class":
            tags.append("text only")
        if not tags:
            unchanged += 1
            continue
        label = f"{x.kind} {x.name}" + (f" → {y.name}" if x.name != y.name else "")
        if tags == ["moved"] and x.source == y.source and not args.side_by_side:
            moves[x.path, y.path].append(x.name)
            continue
        rows.append(f"{', '.join(tags)}  {label}  {x.location} → {y.location}")
        if args.side_by_side and x.source != y.source:
            patch = "".join(
                unified_diff(
                    (x.source + "\n").splitlines(True),
                    (y.source + "\n").splitlines(True),
                    x.path,
                    y.path,
                )
            )
            details.append((label, patch.encode()))
    rows.extend(f"added  {y.kind} {y.name}  {y.location}" for y in new if y in added)
    count = len(rows) + sum(map(len, moves.values()))
    for (a, b), names in moves.items():
        extra = f" +{len(names) - 3} more" if len(names) > 3 else ""
        rows.append(
            f"moved {len(names)} unchanged  {a} → {b}  ({', '.join(names[:3])}{extra})"
        )
    yield f"Python definitions · {count} changes · {unchanged} unchanged in changed files\n".encode()
    for row in rows + notes:
        yield (
            "".join(c if c.isprintable() else ascii(c)[1:-1] for c in row) + "\n"
        ).encode()
    yield b"Python only. Review the full diff for other changes.\n"
    for label, patch in details:
        yield f"\n{label} (relative lines)\n".encode()
        yield render(patch) or patch
