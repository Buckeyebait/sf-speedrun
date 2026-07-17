"""SQLite persistence for SF SpeedRun — dictation history, dictionary, metadata.

Design constraints:
  - stdlib sqlite3 only, one file in the Application Support directory.
  - Never stores audio; transcripts only (and only when history saving is on —
    the app checks that setting before calling add_dictation).
  - Written to from the transcription worker thread, read from the main (UI)
    thread: a single connection with check_same_thread=False guarded by a lock.
  - Lightweight schema versioning via PRAGMA user_version so later revisions
    can migrate without destroying data.
"""
import json
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

MAX_FIELD_LEN = 60

# Each entry bumps user_version by one. Never edit an entry that has shipped —
# append a new one.
MIGRATIONS = [
    """
    CREATE TABLE dictations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,           -- local time, ISO 'YYYY-MM-DD HH:MM:SS'
        transcript TEXT NOT NULL,
        word_count INTEGER NOT NULL,
        recording_seconds REAL NOT NULL,
        wpm REAL NOT NULL,
        processing_seconds REAL NOT NULL,
        mode TEXT NOT NULL CHECK (mode IN ('push_to_talk', 'hands_free'))
    );
    CREATE INDEX idx_dictations_created ON dictations(created_at);

    CREATE TABLE dictionary (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        heard TEXT NOT NULL,
        replacement TEXT NOT NULL
    );
    CREATE UNIQUE INDEX idx_dictionary_heard ON dictionary(heard COLLATE NOCASE);

    CREATE TABLE meta (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    """,
]

SCHEMA_VERSION = len(MIGRATIONS)


class DictionaryValidationError(ValueError):
    """User-facing validation failure for a dictionary entry."""


class Store:
    def __init__(self, path: Path | str):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # WAL lets the UI thread's reads proceed while the worker writes, and
        # busy_timeout retries briefly instead of raising "database is locked"
        # if anything else ever holds the file. (No-ops for :memory: tests.)
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA busy_timeout = 2000")
        self._migrate()

    def close(self):
        with self._lock:
            self._conn.close()

    # -- schema ---------------------------------------------------------------

    def _migrate(self):
        with self._lock:
            version = self._conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"database schema v{version} is newer than this build (v{SCHEMA_VERSION})"
                )
            for i in range(version, SCHEMA_VERSION):
                # Each migration + its version bump commits atomically —
                # executescript would autocommit statement-by-statement, and a
                # failure partway through would leave a half-migrated database
                # that bricks every subsequent launch.
                try:
                    self._conn.execute("BEGIN")
                    for stmt in MIGRATIONS[i].split(";"):
                        if stmt.strip():
                            self._conn.execute(stmt)
                    self._conn.execute(f"PRAGMA user_version = {i + 1}")
                    self._conn.commit()
                except Exception:
                    self._conn.rollback()
                    raise

    @property
    def schema_version(self) -> int:
        with self._lock:
            return self._conn.execute("PRAGMA user_version").fetchone()[0]

    # -- meta -----------------------------------------------------------------

    def get_meta(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str):
        with self._lock:
            self._conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self._conn.commit()

    # -- dictations -----------------------------------------------------------

    def add_dictation(
        self,
        transcript: str,
        word_count: int,
        recording_seconds: float,
        wpm: float,
        processing_seconds: float,
        mode: str,
        created_at: datetime | None = None,
    ) -> int:
        ts = (created_at or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO dictations "
                "(created_at, transcript, word_count, recording_seconds, wpm, processing_seconds, mode) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ts, transcript, word_count, recording_seconds, wpm, processing_seconds, mode),
            )
            self._conn.commit()
            return cur.lastrowid

    def recent_dictations(self, limit: int = 12) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM dictations ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_dictation(self, dictation_id: int):
        with self._lock:
            self._conn.execute("DELETE FROM dictations WHERE id = ?", (dictation_id,))
            self._conn.commit()

    def delete_all_history(self):
        with self._lock:
            self._conn.execute("DELETE FROM dictations")
            self._conn.commit()

    def totals(self) -> tuple[int, float]:
        """(total words, total recording seconds) across all successful dictations."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(word_count), 0) AS words, "
                "COALESCE(SUM(recording_seconds), 0) AS seconds FROM dictations"
            ).fetchone()
        return int(row["words"]), float(row["seconds"])

    def summary(self, typing_wpm: float) -> dict:
        """Everything the stat cards need, in one aggregate query — no
        per-row materialization in Python, however large the history:
        {count, words, seconds, saved_minutes}. saved_minutes sums the
        per-dictation time-saved metric (each clamped at zero), matching
        stats.time_saved_minutes."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS count, "
                "COALESCE(SUM(word_count), 0) AS words, "
                "COALESCE(SUM(recording_seconds), 0) AS seconds, "
                "COALESCE(SUM(MAX(0, word_count / :wpm - recording_seconds / 60.0)), 0) "
                "AS saved_minutes "
                "FROM dictations",
                {"wpm": float(typing_wpm)},
            ).fetchone()
        return {
            "count": int(row["count"]),
            "words": int(row["words"]),
            "seconds": float(row["seconds"]),
            "saved_minutes": float(row["saved_minutes"]) if typing_wpm > 0 else 0.0,
        }

    def word_second_pairs(self) -> list[tuple[int, float]]:
        """Per-dictation (word_count, recording_seconds) — time saved is summed
        per dictation (each clamped at zero), not computed from grand totals."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT word_count, recording_seconds FROM dictations"
            ).fetchall()
        return [(int(r["word_count"]), float(r["recording_seconds"])) for r in rows]

    def usage_days(self) -> set[date]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT substr(created_at, 1, 10) AS day FROM dictations"
            ).fetchall()
        return {date.fromisoformat(r["day"]) for r in rows}

    def day_totals(self, since: date | None = None) -> dict[date, int]:
        """Per-day word totals; pass `since` to bound the scan to the window
        the chart actually shows instead of aggregating all history."""
        q = "SELECT substr(created_at, 1, 10) AS day, SUM(word_count) AS words FROM dictations"
        params: tuple = ()
        if since is not None:
            q += " WHERE created_at >= ?"
            params = (since.isoformat(),)  # 'YYYY-MM-DD' <= any timestamp that day
        q += " GROUP BY day"
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return {date.fromisoformat(r["day"]): int(r["words"]) for r in rows}

    # -- dictionary -----------------------------------------------------------

    @staticmethod
    def _validate_entry(heard: str, replacement: str) -> tuple[str, str]:
        heard, replacement = heard.strip(), replacement.strip()
        if not heard or not replacement:
            raise DictionaryValidationError("Both fields are required.")
        if len(heard) > MAX_FIELD_LEN or len(replacement) > MAX_FIELD_LEN:
            raise DictionaryValidationError(f"Each field is limited to {MAX_FIELD_LEN} characters.")
        return heard, replacement

    def dictionary_entries(self, search: str = "") -> list[dict]:
        q = "SELECT * FROM dictionary"
        params: tuple = ()
        if search.strip():
            # Escape LIKE wildcards so searching '%' or '_' matches literally.
            term = (
                search.strip()
                .replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            q += " WHERE heard LIKE ? ESCAPE '\\' OR replacement LIKE ? ESCAPE '\\'"
            needle = f"%{term}%"
            params = (needle, needle)
        q += " ORDER BY heard COLLATE NOCASE"
        with self._lock:
            rows = self._conn.execute(q, params).fetchall()
        return [dict(r) for r in rows]

    def _check_duplicate(self, heard: str, exclude_id: int | None):
        """Full-Unicode case-insensitive duplicate check (matching the Cleaner's
        casefold semantics). The SQLite NOCASE index only folds ASCII, so 'café'
        vs 'CAFÉ' would slip past it. Must be called while holding the lock."""
        folded = heard.casefold()
        rows = self._conn.execute("SELECT id, heard FROM dictionary").fetchall()
        for r in rows:
            if r["heard"].casefold() == folded and r["id"] != exclude_id:
                raise DictionaryValidationError(f"An entry for “{heard}” already exists.")

    def add_entry(self, heard: str, replacement: str) -> int:
        heard, replacement = self._validate_entry(heard, replacement)
        with self._lock:
            self._check_duplicate(heard, exclude_id=None)
            try:
                cur = self._conn.execute(
                    "INSERT INTO dictionary(heard, replacement) VALUES(?, ?)",
                    (heard, replacement),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                raise DictionaryValidationError(f"An entry for “{heard}” already exists.") from None
            return cur.lastrowid

    def update_entry(self, entry_id: int, heard: str, replacement: str):
        heard, replacement = self._validate_entry(heard, replacement)
        with self._lock:
            self._check_duplicate(heard, exclude_id=entry_id)
            try:
                cur = self._conn.execute(
                    "UPDATE dictionary SET heard = ?, replacement = ? WHERE id = ?",
                    (heard, replacement, entry_id),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                raise DictionaryValidationError(f"An entry for “{heard}” already exists.") from None
            if cur.rowcount == 0:
                raise DictionaryValidationError("That entry no longer exists.")

    def delete_entry(self, entry_id: int):
        with self._lock:
            self._conn.execute("DELETE FROM dictionary WHERE id = ?", (entry_id,))
            self._conn.commit()

    def dictionary_as_dict(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT heard, replacement FROM dictionary").fetchall()
        return {r["heard"]: r["replacement"] for r in rows}

    def export_dictionary(self, path: Path | str):
        Path(path).write_text(
            json.dumps(self.dictionary_as_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def import_dictionary_json(self, path: Path | str) -> int:
        """One-time import from the legacy dictionary.json. Skips entries that
        collide (case-insensitively) with what's already in the table."""
        path = Path(path)
        if not path.exists():
            return 0
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return 0
        imported = 0
        for heard, replacement in data.items():
            if not isinstance(heard, str) or not isinstance(replacement, str):
                continue
            try:
                self.add_entry(heard, replacement)
                imported += 1
            except DictionaryValidationError:
                continue
        return imported
