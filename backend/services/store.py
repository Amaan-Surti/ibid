"""
Persistence for research jobs (SQLite, stdlib only).

Each job's full ResearchState is stored as one JSON document, plus a few
columns for listing. This is deliberately simple: one table, written at
stage boundaries and at the end of a run, so results survive a server
restart and past research can be reopened from the UI.
"""

from __future__ import annotations
import os
import json
import sqlite3
import threading
from datetime import datetime
from typing import Optional

from state import ResearchState

DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(os.path.dirname(__file__)),
                                            "data", "veridraft.db"))
_lock = threading.Lock()
_conn: Optional[sqlite3.Connection] = None


def _db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                job_id      TEXT PRIMARY KEY,
                query       TEXT NOT NULL,
                status      TEXT NOT NULL,
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL,
                papers      INTEGER NOT NULL DEFAULT 0,
                cost_usd    REAL NOT NULL DEFAULT 0,
                state_json  TEXT NOT NULL
            )""")
        _conn.execute("""
            CREATE TABLE IF NOT EXISTS fulltexts (
                job_id      TEXT NOT NULL,
                paper_id    TEXT NOT NULL,
                source      TEXT NOT NULL,      -- open_access | upload
                url         TEXT,
                pages_json  TEXT NOT NULL,      -- list of page texts
                created_at  TEXT NOT NULL,
                PRIMARY KEY (job_id, paper_id)
            )""")
        _conn.execute("""
            CREATE TABLE IF NOT EXISTS vectors (
                job_id TEXT NOT NULL, paper_id TEXT NOT NULL, model TEXT NOT NULL,
                blob BLOB NOT NULL, PRIMARY KEY (job_id, paper_id, model)
            )""")
        cols = {r["name"] for r in _conn.execute("PRAGMA table_info(jobs)").fetchall()}
        if "title" not in cols:
            _conn.execute("ALTER TABLE jobs ADD COLUMN title TEXT")
            _conn.execute("ALTER TABLE jobs ADD COLUMN review_size TEXT")
        _conn.commit()
    return _conn


def init() -> None:
    """Create the DB and mark jobs left running by a previous process as failed."""
    with _lock:
        db = _db()
        for row in db.execute("SELECT job_id, state_json FROM jobs WHERE state_json LIKE '%\"draft\": {\"status\": \"running\"%'").fetchall():
            state = json.loads(row["state_json"])
            if (state.get("draft") or {}).get("status") == "running":
                state["draft"].update(status="failed", error="Interrupted: the server stopped while writing.")
                _write(db, state)
        for row in db.execute("SELECT job_id, state_json FROM jobs WHERE state_json LIKE '%\"fulltext_job\": {\"status\": \"running\"%'").fetchall():
            state = json.loads(row["state_json"])
            state["fulltext_job"].update(status="failed", error="Interrupted: the server stopped while fetching.")
            _write(db, state)
        for row in db.execute("SELECT job_id, state_json FROM jobs WHERE state_json LIKE '%\"library_job\": {%\"status\": \"running\"%'").fetchall():
            state = json.loads(row["state_json"])
            if (state.get("library_job") or {}).get("status") == "running":
                state["library_job"].update(status="failed", error="Interrupted: the server stopped.")
                _write(db, state)
        rows = db.execute(
            "SELECT job_id, state_json FROM jobs WHERE status NOT IN ('done', 'failed')"
        ).fetchall()
        for row in rows:
            state = json.loads(row["state_json"])
            state["status"] = "failed"
            state["agent_trace"].append({
                "timestamp": datetime.now().isoformat(), "agent": "orchestrator",
                "event": "pipeline_failed", "status": "failed",
                "detail": "Interrupted: the server stopped before this job finished.",
            })
            _write(db, state)
        db.commit()


def save(state: ResearchState) -> None:
    with _lock:
        db = _db()
        _write(db, state)
        db.commit()


def _write(db: sqlite3.Connection, state: dict) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    created = state["agent_trace"][0]["timestamp"] if state["agent_trace"] else now
    db.execute("""
        INSERT INTO jobs (job_id, query, status, created_at, updated_at, papers, cost_usd, state_json,
                          title, review_size)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(job_id) DO UPDATE SET
            status=excluded.status, updated_at=excluded.updated_at,
            papers=excluded.papers, cost_usd=excluded.cost_usd,
            state_json=excluded.state_json, title=excluded.title, review_size=excluded.review_size
    """, (state["job_id"], state["query"], state["status"], created[:19], now,
          len(state["papers"]), state["metrics"].get("cost_usd", 0.0),
          json.dumps(state, default=str), state.get("title") or None, state.get("review_size")))


def load(job_id: str) -> Optional[dict]:
    with _lock:
        row = _db().execute("SELECT state_json FROM jobs WHERE job_id = ?",
                            (job_id,)).fetchone()
    return json.loads(row["state_json"]) if row else None


def list_jobs(limit: int = 200) -> list[dict]:
    with _lock:
        rows = _db().execute("""
            SELECT job_id, query, status, created_at, updated_at, papers, cost_usd, title, review_size
            FROM jobs ORDER BY updated_at DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(r) for r in rows]


def delete(job_id: str) -> None:
    with _lock:
        db = _db()
        for table in ("jobs", "fulltexts", "vectors"):
            db.execute(f"DELETE FROM {table} WHERE job_id = ?", (job_id,))
        db.commit()


# ──────────────────────────────────────────────
# Full texts (kept out of the job JSON: they are large and rarely needed)
# ──────────────────────────────────────────────

def save_fulltext(job_id: str, paper_id: str, source: str, url: Optional[str], pages: list[str]) -> None:
    with _lock:
        db = _db()
        db.execute("""INSERT OR REPLACE INTO fulltexts VALUES (?, ?, ?, ?, ?, ?)""",
                   (job_id, paper_id, source, url, json.dumps(pages),
                    datetime.now().isoformat(timespec="seconds")))
        db.commit()


def load_fulltext(job_id: str, paper_id: str) -> Optional[list[str]]:
    with _lock:
        row = _db().execute("SELECT pages_json FROM fulltexts WHERE job_id = ? AND paper_id = ?",
                            (job_id, paper_id)).fetchone()
    return json.loads(row["pages_json"]) if row else None


def save_vectors(job_id: str, paper_id: str, model: str, vecs: list) -> None:
    from services.embeddings import pack
    with _lock:
        db = _db()
        db.execute("INSERT OR REPLACE INTO vectors VALUES (?, ?, ?, ?)", (job_id, paper_id, model, pack(vecs)))
        db.commit()


def load_vectors(job_id: str, paper_id: str, model: str) -> Optional[list]:
    from services.embeddings import unpack
    with _lock:
        row = _db().execute("SELECT blob FROM vectors WHERE job_id = ? AND paper_id = ? AND model = ?",
                            (job_id, paper_id, model)).fetchone()
    return unpack(row["blob"]) if row else None
