"""SQLite job journal (WAL, explicit transactions, versioned migrations).

Only metadata is stored; media bytes never enter the database.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..models import ItemState, JobState, ManifestItem

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY, state TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL,
        started_at REAL, completed_at REAL, destination TEXT NOT NULL, options TEXT NOT NULL,
        device TEXT NOT NULL, selection TEXT NOT NULL, planned INTEGER NOT NULL DEFAULT 0,
        message TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        source_ref TEXT NOT NULL, root_id TEXT NOT NULL, source_path TEXT NOT NULL,
        relative_path TEXT NOT NULL, dest_relative TEXT NOT NULL, is_directory INTEGER NOT NULL,
        size INTEGER, modified_time REAL, state TEXT NOT NULL, bytes_copied INTEGER NOT NULL DEFAULT 0,
        sha256 TEXT NOT NULL DEFAULT '', retries INTEGER NOT NULL DEFAULT 0,
        error_code TEXT NOT NULL DEFAULT '', error_message TEXT NOT NULL DEFAULT '',
        final_path TEXT NOT NULL DEFAULT '', part_path TEXT NOT NULL DEFAULT '', committed_mtime REAL,
        note TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX items_job_state ON items(job_id, state, id);
    CREATE TABLE events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
        timestamp REAL NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL
    );
    CREATE INDEX events_job ON events(job_id, id);
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
)

_ITEM_COLUMNS = (
    "job_id", "source_ref", "root_id", "source_path", "relative_path", "dest_relative", "is_directory",
    "size", "modified_time", "state", "bytes_copied", "sha256", "retries", "error_code", "error_message",
    "final_path", "part_path", "committed_mtime", "note",
)  # fmt: skip


@dataclass
class JobRecord:
    id: str
    state: JobState
    created_at: float
    updated_at: float
    started_at: float | None
    completed_at: float | None
    destination: str
    options: dict[str, Any]
    device: dict[str, Any]
    selection: list[dict[str, Any]]
    planned: bool
    message: str


class JobRepository:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def _migrate(self) -> None:
        with self._lock:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise RuntimeError("The job database was created by a newer version of AWI Transfer.")
            for number in range(version, len(MIGRATIONS)):
                self._db.executescript(f"BEGIN;{MIGRATIONS[number]}PRAGMA user_version={number + 1};COMMIT;")

    @property
    def schema_version(self) -> int:
        with self._lock:
            return self._db.execute("PRAGMA user_version").fetchone()[0]

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- jobs ------------------------------------------------------------
    def create_job(self, job_id: str, destination: str, options: dict, device: dict, selection: list[dict]) -> None:
        now = time.time()
        with self.transaction() as db:
            db.execute(
                "INSERT INTO jobs(id,state,created_at,updated_at,destination,options,device,selection)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (job_id, JobState.PLANNING, now, now, destination, json.dumps(options), json.dumps(device),
                 json.dumps(selection)),
            )  # fmt: skip

    @staticmethod
    def _job(row: sqlite3.Row) -> JobRecord:
        data = dict(row)
        for key in ("options", "device", "selection"):
            data[key] = json.loads(data[key])
        data["state"] = JobState(data["state"])
        data["planned"] = bool(data["planned"])
        return JobRecord(**data)

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return self._job(row) if row else None

    def list_jobs(self, limit: int = 500) -> list[JobRecord]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._job(r) for r in rows]

    def update_job(self, job_id: str, **fields: Any) -> None:
        allowed = {"state", "started_at", "completed_at", "planned", "message", "options", "device", "destination"}
        if not fields.keys() <= allowed:
            raise ValueError(f"unknown job fields: {fields.keys() - allowed}")
        for key in ("options", "device"):
            if key in fields:
                fields[key] = json.dumps(fields[key])
        fields["updated_at"] = time.time()
        assignments = ",".join(f"{k}=?" for k in fields)
        with self.transaction() as db:
            db.execute(f"UPDATE jobs SET {assignments} WHERE id=?", (*fields.values(), job_id))

    def delete_job(self, job_id: str) -> None:
        """Remove history only; destination files are never touched."""
        with self.transaction() as db:
            db.execute("DELETE FROM jobs WHERE id=?", (job_id,))

    # -- items -----------------------------------------------------------
    def add_items(self, items: Iterable[ManifestItem]) -> None:
        sql = f"INSERT INTO items({','.join(_ITEM_COLUMNS)}) VALUES({','.join('?' * len(_ITEM_COLUMNS))})"
        rows = []
        for item in items:
            values = {c: getattr(item, c) for c in _ITEM_COLUMNS}
            values["source_path"] = json.dumps(list(item.source_path))
            values["is_directory"] = int(item.is_directory)
            rows.append(tuple(values.values()))
        if rows:
            with self.transaction() as db:
                db.executemany(sql, rows)

    def clear_items(self, job_id: str) -> None:
        with self.transaction() as db:
            db.execute("DELETE FROM items WHERE job_id=?", (job_id,))

    @staticmethod
    def _item(row: sqlite3.Row) -> ManifestItem:
        data = dict(row)
        data["source_path"] = tuple(json.loads(data["source_path"]))
        data["is_directory"] = bool(data["is_directory"])
        data["state"] = ItemState(data["state"])
        return ManifestItem(**data)

    def get_item(self, item_id: int) -> ManifestItem | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
        return self._item(row) if row else None

    def iter_items(
        self, job_id: str, states: Iterable[ItemState] | None = None, batch: int = 500
    ) -> Iterator[ManifestItem]:
        """Paged iteration so very large manifests are not held in memory."""
        wanted = [str(s) for s in states] if states is not None else []
        clause = f" AND state IN ({','.join('?' * len(wanted))})" if states is not None else ""
        last = 0
        while True:
            with self._lock:
                rows = self._db.execute(
                    f"SELECT * FROM items WHERE job_id=? AND id>?{clause} ORDER BY id LIMIT ?",
                    (job_id, last, *wanted, batch),
                ).fetchall()
            if not rows:
                return
            last = rows[-1]["id"]
            for row in rows:
                yield self._item(row)

    def update_item(self, item: ManifestItem, **fields: Any) -> None:
        """Persist a state transition and mirror it onto ``item``."""
        unknown = fields.keys() - set(_ITEM_COLUMNS)
        if unknown:
            raise ValueError(f"unknown item fields: {unknown}")
        values = dict(fields)
        if "source_path" in values:
            values["source_path"] = json.dumps(list(values["source_path"]))
        assignments = ",".join(f"{k}=?" for k in values)
        with self.transaction() as db:
            db.execute(f"UPDATE items SET {assignments} WHERE id=?", (*values.values(), item.id))
        for key, value in fields.items():
            setattr(item, key, value)

    def counts(self, job_id: str) -> dict[str, int]:
        """File counts per state (folders excluded)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT state, COUNT(*) FROM items WHERE job_id=? AND is_directory=0 GROUP BY state", (job_id,)
            ).fetchall()
        counts = {s.value: 0 for s in ItemState}
        counts.update({r[0]: r[1] for r in rows})
        return counts

    def totals(self, job_id: str) -> dict[str, int]:
        with self._lock:
            row = self._db.execute(
                """SELECT
                    COALESCE(SUM(is_directory=0),0) AS files,
                    COALESCE(SUM(is_directory=1),0) AS folders,
                    COALESCE(SUM(CASE WHEN is_directory=0 AND state!='UNAVAILABLE' THEN size END),0) AS known_bytes,
                    COALESCE(SUM(is_directory=0 AND size IS NULL),0) AS unknown_sizes,
                    COALESCE(SUM(CASE WHEN state='VERIFIED' THEN bytes_copied END),0) AS verified_bytes,
                    COALESCE(SUM(note LIKE 'renamed:%'),0) AS renamed,
                    COALESCE(SUM(state='UNAVAILABLE'),0) AS unavailable,
                    COALESCE(SUM(is_directory=1 AND state NOT IN ('VERIFIED','PENDING','INTERRUPTED')),0)
                        AS folder_problems,
                    COALESCE(SUM(state IN ('PENDING','COPYING','VERIFYING','RETRY_WAIT','INTERRUPTED')),0)
                        AS unfinished
                   FROM items WHERE job_id=?""",
                (job_id,),
            ).fetchone()
        return dict(row)

    # -- events & settings ----------------------------------------------
    def add_event(self, job_id: str, level: str, message: str) -> None:
        with self.transaction() as db:
            db.execute(
                "INSERT INTO events(job_id,timestamp,level,message) VALUES(?,?,?,?)",
                (job_id, time.time(), level, message),
            )

    def events(self, job_id: str, limit: int = 1000) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT timestamp,level,message FROM events WHERE job_id=? ORDER BY id DESC LIMIT ?", (job_id, limit)
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def purge_events(self, older_than: float) -> int:
        with self.transaction() as db:
            return db.execute("DELETE FROM events WHERE timestamp<?", (older_than,)).rowcount

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            rows = self._db.execute("SELECT key,value FROM settings").fetchall()
        return {r[0]: json.loads(r[1]) for r in rows}

    def set_settings(self, values: dict[str, Any]) -> None:
        with self.transaction() as db:
            db.executemany(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                [(k, json.dumps(v)) for k, v in values.items()],
            )
