"""Persistent SQLite project store seeded with strictly synthetic Project Atlas data."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from app.privacy import redact_text

_DEFAULT_SEED_PATH = Path(__file__).parent / "data" / "seed_project_atlas.json"


class ProjectStore:
    """SQLite-backed store for deliverables, action items, blockers, and digests."""

    def __init__(self, db_path: str | Path, seed_path: Path = _DEFAULT_SEED_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.seed_path = seed_path
        self._init_schema()
        self._seed_if_empty()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS deliverables (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    workstream TEXT NOT NULL,
                    due_date TEXT NOT NULL,
                    status TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS action_items (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    due_date TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    status TEXT NOT NULL,
                    source TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS blockers (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    workstream TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    impact TEXT NOT NULL,
                    status TEXT NOT NULL,
                    escalated INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS meeting_summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meeting_title TEXT NOT NULL,
                    meeting_date TEXT NOT NULL,
                    redacted_transcript TEXT NOT NULL,
                    extracted_actions_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS published_digests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    audience TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    summary TEXT NOT NULL
                );
                """
            )

    def _seed_if_empty(self) -> None:
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM deliverables").fetchone()[0]
            if count > 0 or not self.seed_path.exists():
                return
            seed = json.loads(self.seed_path.read_text(encoding="utf-8"))
            for item in seed.get("deliverables", []):
                conn.execute(
                    """
                    INSERT INTO deliverables (id, title, owner, workstream, due_date, status, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        item["title"],
                        item["owner"],
                        item["workstream"],
                        item["due_date"],
                        item["status"],
                        item.get("notes", ""),
                    ),
                )
            for item in seed.get("action_items", []):
                conn.execute(
                    """
                    INSERT INTO action_items (id, title, owner, due_date, priority, status, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        item["title"],
                        item["owner"],
                        item["due_date"],
                        item["priority"],
                        item["status"],
                        item["source"],
                    ),
                )
            for item in seed.get("blockers", []):
                conn.execute(
                    """
                    INSERT INTO blockers (
                        id, title, workstream, severity, owner, impact, status, escalated
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        item["title"],
                        item["workstream"],
                        item["severity"],
                        item["owner"],
                        item["impact"],
                        item["status"],
                        1 if item.get("escalated") else 0,
                    ),
                )

    def list_overdue_deliverables(
        self, reference_date: str, workstream: str | None = None
    ) -> list[dict[str, Any]]:
        """Returns open deliverables whose ``due_date`` is before ``reference_date``."""
        query = """
            SELECT id, title, owner, workstream, due_date, status, notes
            FROM deliverables
            WHERE status != 'completed' AND due_date < ?
        """
        params: list[Any] = [reference_date]
        if workstream:
            query += " AND LOWER(workstream) = LOWER(?)"
            params.append(workstream)
        query += " ORDER BY due_date ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def list_open_blockers(self) -> list[dict[str, Any]]:
        """Returns all open blockers ordered by severity."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, workstream, severity, owner, impact, status, escalated
                FROM blockers
                WHERE status = 'open'
                ORDER BY CASE severity
                    WHEN 'critical' THEN 1
                    WHEN 'high' THEN 2
                    WHEN 'medium' THEN 3
                    ELSE 4
                END
                """
            ).fetchall()
        return [dict(row) | {"escalated": bool(row["escalated"])} for row in rows]

    def add_action_item(
        self,
        title: str,
        owner: str,
        due_date: str,
        priority: str,
        source: str,
    ) -> dict[str, Any]:
        """Persists a new action item with a deterministic sequential ID."""
        with self._connect() as conn:
            next_num = conn.execute("SELECT COUNT(*) FROM action_items").fetchone()[0] + 1
            item_id = f"ACT-{next_num:03d}"
            clean_title = redact_text(title)
            clean_source = redact_text(source)
            conn.execute(
                """
                INSERT INTO action_items (id, title, owner, due_date, priority, status, source)
                VALUES (?, ?, ?, ?, ?, 'open', ?)
                """,
                (item_id, clean_title, owner, due_date, priority, clean_source),
            )
        return {
            "id": item_id,
            "title": clean_title,
            "owner": owner,
            "due_date": due_date,
            "priority": priority,
            "status": "open",
            "source": clean_source,
        }

    def add_blocker_escalation(
        self,
        title: str,
        workstream: str,
        severity: str,
        owner: str,
        impact: str,
    ) -> dict[str, Any]:
        """Records a blocker and marks high/critical items as escalated."""
        escalated = severity in {"high", "critical"}
        with self._connect() as conn:
            next_num = conn.execute("SELECT COUNT(*) FROM blockers").fetchone()[0] + 1
            blocker_id = f"BLK-{next_num:03d}"
            clean_title = redact_text(title)
            clean_impact = redact_text(impact)
            conn.execute(
                """
                INSERT INTO blockers (
                    id, title, workstream, severity, owner, impact, status, escalated
                ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    blocker_id,
                    clean_title,
                    workstream,
                    severity,
                    owner,
                    clean_impact,
                    1 if escalated else 0,
                ),
            )
        return {
            "id": blocker_id,
            "title": clean_title,
            "workstream": workstream,
            "severity": severity,
            "owner": owner,
            "impact": clean_impact,
            "status": "open",
            "escalated": escalated,
        }

    def save_meeting_summary(
        self,
        meeting_title: str,
        meeting_date: str,
        transcript: str,
        extracted_actions: list[str],
    ) -> int:
        """Stores a PII-redacted meeting transcript and extracted action items."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO meeting_summaries (
                    meeting_title, meeting_date, redacted_transcript, extracted_actions_json
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    redact_text(meeting_title),
                    meeting_date,
                    redact_text(transcript),
                    json.dumps([redact_text(a) for a in extracted_actions]),
                ),
            )
            return int(cursor.lastrowid or 0)

    def save_published_digest(self, audience: str, subject: str, summary: str) -> int:
        """Records a confirmed stakeholder digest dispatch."""
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO published_digests (audience, subject, summary)
                VALUES (?, ?, ?)
                """,
                (audience, redact_text(subject), redact_text(summary)),
            )
            return int(cursor.lastrowid or 0)
