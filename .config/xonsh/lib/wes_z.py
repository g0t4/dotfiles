"""Native xonsh z: frecency-based directory tracking without Fish.

Reads/writes the same ~/.local/share/z/data file as Fish z
(format: path|rank|last_visit_epoch, one per line).

Unlike Fish z, entries are NEVER silently evicted.  Ranks decay
via aging but records persist until explicitly cleaned.
"""

from __future__ import annotations

import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


class ZError(RuntimeError):
    pass


@dataclass(frozen=True)
class ZEntry:
    path: Path
    frecency: float


def _frecent(rank: float, last_visit: float, now: float) -> float:
    """Time-decayed frecency score (matches Fish z's awk algorithm)."""
    dx = now - last_visit
    if dx < 3600:
        return rank * 4
    if dx < 86400:
        return rank * 2
    if dx < 604800:
        return rank / 2
    return rank / 4


@dataclass
class _Record:
    """Internal mutable record for read-modify-write cycles."""

    path: str
    rank: float
    last_visit: float
    pinned: bool = False


class ZDatabase:
    """Pure-Python frecency directory database.

    Storage: ~/.local/share/z/data
    Format:  path|rank|last_visit_epoch  (one per line)

    Unlike Fish z, entries are NEVER silently evicted.  The ``$2 >= 1``
    awk filter in Fish's __z_add silently deletes entries whose rank
    decays below 1.0 after aging.  This implementation ages ranks but
    keeps every record.
    """

    AGING_THRESHOLD = 1000
    AGING_FACTOR = 0.9

    def __init__(self, path: str | Path | None = None):
        if path is None:
            path = Path.home() / ".local/share/z" / "data"
        self.path = Path(path)

    # ── persistence ──────────────────────────────────────────────

    def _load(self) -> list[_Record]:
        if not self.path.exists():
            return []
        records: list[_Record] = []
        for line in self.path.read_text().splitlines():
            parts = line.split("|")
            if len(parts) < 3:
                continue
            try:
                rank = float(parts[1])
                last_visit = float(parts[2])
            except ValueError:
                continue
            pinned = len(parts) > 3 and parts[3] == "1"
            records.append(_Record(path=parts[0], rank=rank, last_visit=last_visit, pinned=pinned))
        return records

    def _save(self, records: list[_Record]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                for record in records:
                    line = f"{record.path}|{record.rank}|{record.last_visit}"
                    if record.pinned:
                        line += "|1"
                    fh.write(line + "\n")
            os.replace(tmp_path, self.path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    # ── recording ────────────────────────────────────────────────

    def record(self, directory: str | Path) -> bool:
        directory = Path(directory).expanduser().resolve()
        if not directory.is_dir():
            return False
        if directory == Path.home():
            return False

        records = self._load()
        now = time.time()
        found = False

        for record in records:
            if record.path == str(directory):
                record.rank += 1
                record.last_visit = now
                found = True
                break

        if not found:
            records.append(_Record(path=str(directory), rank=1, last_visit=now))

        total = sum(record.rank for record in records)
        if total > self.AGING_THRESHOLD:
            for record in records:
                record.rank *= self.AGING_FACTOR

        self._save(records)
        return True

    # ── querying ─────────────────────────────────────────────────

    def entries(self, *, recent: bool = False) -> list[ZEntry]:
        """Return existing directories with scores, sorted best-first."""
        now = time.time()
        result: list[ZEntry] = []
        for record in self._load():
            path = Path(record.path)
            if not path.is_dir():
                continue
            if recent:
                score = record.last_visit - now
            else:
                score = _frecent(record.rank, record.last_visit, now)
            result.append(ZEntry(path=path, frecency=score))
        result.sort(key=lambda entry: entry.frecency, reverse=True)
        return result

    def _score(self, record: _Record, now: float, *, rank_only: bool = False, recent_only: bool = False) -> float:
        if rank_only:
            return record.rank
        if recent_only:
            return record.last_visit - now
        return _frecent(record.rank, record.last_visit, now)

    def resolve(
        self,
        args: Sequence[str],
        *,
        rank_only: bool = False,
        recent_only: bool = False,
    ) -> Path:
        if not args:
            raise ZError("no query provided")

        query = ".*".join(re.escape(arg) for arg in args)
        cs_pattern = re.compile(query)
        ci_pattern = re.compile(query, re.IGNORECASE)
        now = time.time()

        best_cs: _Record | None = None
        best_cs_score = float("-inf")
        best_ci: _Record | None = None
        best_ci_score = float("-inf")

        for record in self._load():
            score = self._score(record, now, rank_only=rank_only, recent_only=recent_only)
            if cs_pattern.search(record.path):
                if score > best_cs_score:
                    best_cs_score = score
                    best_cs = record
            elif ci_pattern.search(record.path):
                if score > best_ci_score:
                    best_ci_score = score
                    best_ci = record

        # Prefer pinned directories over non-pinned matches
        best = best_cs or best_ci
        
        # Check for any pinned match
        for record in self._load():
            if not record.pinned:
                continue
            if cs_pattern.search(record.path):
                best = record
                break
            if best is None and ci_pattern.search(record.path):
                best = record
        
        if best is None:
            raise ZError(f"'{' '.join(args)}' did not match any results")

        destination = Path(best.path)
        if not destination.is_dir():
            raise ZError(
                f"z result is not a directory: {destination}\n"
                "run `z --clean` to remove non-existent dirs from z cache"
            )
        return destination

    def list_matches(
        self,
        args: Sequence[str],
        *,
        rank_only: bool = False,
        recent_only: bool = False,
    ) -> list[tuple[float, Path]]:
        """Return all matching entries with scores, sorted best-first."""
        if not args:
            raise ZError("no query provided")

        query = ".*".join(re.escape(arg) for arg in args)
        cs_pattern = re.compile(query)
        ci_pattern = re.compile(query, re.IGNORECASE)
        now = time.time()

        matches: list[tuple[float, Path]] = []
        for record in self._load():
            score = self._score(record, now, rank_only=rank_only, recent_only=recent_only)
            if cs_pattern.search(record.path) or ci_pattern.search(record.path):
                matches.append((score, Path(record.path)))

        matches.sort(key=lambda match: match[0], reverse=True)
        return matches

    # ── maintenance ──────────────────────────────────────────────

    def clean(self) -> int:
        """Remove entries whose paths no longer exist.  Returns count removed."""
        records = self._load()
        valid = [record for record in records if Path(record.path).is_dir()]
        removed = len(records) - len(valid)
        if removed:
            self._save(valid)
        return removed

    def purge(self) -> None:
        """Remove all entries."""
        self._save([])

    def delete(self, directory: str | Path) -> None:
        """Remove a specific directory from the database."""
        directory = Path(directory).expanduser().resolve()
        records = self._load()
        self._save([r for r in records if r.path != str(directory)])

    def pin(self, directory: str | Path) -> bool:
        """Mark a directory as pinned (always ranks first)."""
        directory = Path(directory).expanduser().resolve()
        if not directory.is_dir():
            return False
        records = self._load()
        for record in records:
            if record.path == str(directory):
                record.pinned = True
                self._save(records)
                return True
        # Not in database yet — add it
        records.append(_Record(path=str(directory), rank=1, last_visit=time.time(), pinned=True))
        self._save(records)
        return True

    def unpin(self, directory: str | Path) -> bool:
        """Remove pin from a directory."""
        directory = Path(directory).expanduser().resolve()
        records = self._load()
        for record in records:
            if record.path == str(directory):
                record.pinned = False
                self._save(records)
                return True
        return False

    def pinned(self) -> list[ZEntry]:
        """Return all pinned directories."""
        now = time.time()
        result = []
        for record in self._load():
            if not record.pinned:
                continue
            path = Path(record.path)
            if not path.is_dir():
                continue
            score = _frecent(record.rank, record.last_visit, now)
            result.append(ZEntry(path=path, frecency=score))
        result.sort(key=lambda entry: entry.frecency, reverse=True)
        return result


    def suggest(self, args: Sequence[str], *, limit: int = 10) -> list[Path]:
        """When resolve fails, search pinned dirs' subdirs for partial matches.
        
        Returns paths that partially match the query within pinned directories.
        """
        if not args:
            return []
        
        query = " ".join(args).lower()
        query_words = set(query.split())
        
        suggestions: list[tuple[int, Path]] = []
        
        # Get pinned directories
        pinned = self.pinned()
        if not pinned:
            return []
        
        # Search subdirs of each pinned directory (2 levels deep)
        for entry in pinned:
            base = entry.path
            if not base.is_dir():
                continue
            
            # Check immediate subdirs
            try:
                for child in base.iterdir():
                    if not child.is_dir():
                        continue
                    
                    child_name = child.name.lower()
                    child_str = str(child).lower()
                    
                    # Score based on how well it matches
                    score = 0
                    
                    # Exact substring match in name
                    if query in child_name:
                        score += 100
                    
                    # All query words appear in path
                    if all(word in child_str for word in query_words):
                        score += 50
                    
                    # Check one level deeper
                    try:
                        for grandchild in child.iterdir():
                            if not grandchild.is_dir():
                                continue
                            
                            grandchild_name = grandchild.name.lower()
                            grandchild_str = str(grandchild).lower()
                            
                            if query in grandchild_name:
                                score += 80
                            elif all(word in grandchild_str for word in query_words):
                                score += 40
                    except (PermissionError, OSError):
                        pass
                    
                    if score > 0:
                        suggestions.append((score, child))
                    
                    # Also add grandchild if it matches well
                    if any(word in grandchild_name for word in query_words):
                        suggestions.append((score, grandchild))
                        
            except (PermissionError, OSError):
                continue
        
        # Sort by score descending, then by path for consistency
        suggestions.sort(key=lambda x: (-x[0], str(x[1])))
        
        # Return unique paths, limit results
        seen = set()
        result = []
        for score, path in suggestions:
            if path not in seen:
                seen.add(path)
                result.append(path)
                if len(result) >= limit:
                    break
        
        return result

    # ── diagnostics ──────────────────────────────────────────────

    def diagnostic_snapshot(self) -> tuple[str, list[dict]]:
        """Read all records including missing paths, for diagnostics."""
        database = str(self.path)
        records = [
            {"path": r.path, "rank": r.rank, "last_visit": r.last_visit}
            for r in self._load()
        ]
        return database, records
