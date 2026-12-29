"""Small, shared stack for independent Slop Reel processes."""

import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

logger = logging.getLogger(__name__)
LIMIT = 5


class RecentReviews:
    def __init__(self, directory):
        self.path = directory / "recent.sqlite3"

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=1)
        db.execute("""CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY, path TEXT UNIQUE, playlist TEXT,
            position REAL, playground INTEGER, pending INTEGER)""")
        return db

    def remember(self, window, playground):
        try:
            with closing(self._connect()) as db, db:
                db.execute(
                    "INSERT OR REPLACE INTO reviews VALUES(NULL,?,?,?,?,1)",
                    (
                        str(window.path),
                        json.dumps(list(map(str, window.playlist))),
                        window.player.position,
                        playground,
                    ),
                )
                db.execute(
                    "DELETE FROM reviews WHERE id NOT IN "
                    "(SELECT id FROM reviews ORDER BY id DESC LIMIT ?)",
                    (LIMIT,),
                )
        except sqlite3.Error:
            logger.exception("Could not remember closed review")

    def recent(self):
        try:
            with closing(self._connect()) as db:
                return [
                    Path(row[0])
                    for row in db.execute("SELECT path FROM reviews ORDER BY id DESC")
                    if Path(row[0]).is_file()
                ]
        except sqlite3.Error:
            logger.exception("Could not read recent reviews")
            return []

    def take(self, path=None):
        """Claim once across processes. Explicit menu picks remain repeatable."""
        try:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                rows = (
                    db.execute(
                        "SELECT id,path,playlist,position,playground FROM reviews "
                        "WHERE pending=1 ORDER BY id DESC"
                    )
                    if path is None
                    else db.execute(
                        "SELECT id,path,playlist,position,playground FROM reviews WHERE path=?",
                        (str(path),),
                    )
                )
                for key, video, playlist, position, playground in rows.fetchall():
                    db.execute("UPDATE reviews SET pending=0 WHERE id=?", (key,))
                    paths = tuple(
                        p for p in map(Path, json.loads(playlist)) if p.is_file()
                    )
                    if Path(video) in paths:
                        return paths, paths.index(Path(video)), position, playground
        except (sqlite3.Error, ValueError, TypeError):
            logger.exception("Could not reopen review")
