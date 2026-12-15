"""Stores what clinicians do with each alert.

Acting on an alert (prescribed / not appropriate / dismissed …) is recorded
with the model version and likelihood at that moment. This is the feedback
loop: it measures whether alerts are useful (acceptance rate) and becomes
labelled data for the next model.

SQLite keeps the demo self-contained. In production this would be a managed
database (e.g. Postgres) — only this class would change.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_actions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id    INTEGER NOT NULL,
    action        TEXT    NOT NULL,
    reason        TEXT,
    user          TEXT    NOT NULL,
    created_at    TEXT    NOT NULL,
    model_version TEXT,
    likelihood    REAL
);
CREATE INDEX IF NOT EXISTS ix_actions_patient ON alert_actions (patient_id, id);
"""


class ActionStore:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)

    def add(
        self,
        patient_id: int,
        action: str,
        reason: str | None,
        user: str,
        model_version: str | None,
        likelihood: float | None,
    ) -> dict:
        created = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO alert_actions (patient_id, action, reason, user, created_at, model_version, likelihood)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (patient_id, action, reason, user, created, model_version, likelihood),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM alert_actions WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def for_patient(self, patient_id: int) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM alert_actions WHERE patient_id = ? ORDER BY id DESC", (patient_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def all_actions(self) -> list[dict]:
        """Every recorded action, oldest first (for outcome reporting)."""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM alert_actions ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def latest_status(self) -> dict[int, str]:
        """patient_id -> most recent action."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT patient_id, action FROM alert_actions WHERE id IN "
                "(SELECT MAX(id) FROM alert_actions GROUP BY patient_id)"
            ).fetchall()
        return {r["patient_id"]: r["action"] for r in rows}

    def close(self) -> None:
        with self._lock:
            self._conn.close()
