"""SQLite persistence: schema bootstrap, queries and scope-aware helpers."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import settings

SEED_SESSION = "seed"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('admin', 'technician')),
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS reports (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER REFERENCES users(id) ON DELETE SET NULL,
    session_id      TEXT,
    source_type     TEXT    NOT NULL DEFAULT 'text',
    source_filename TEXT,
    report_text     TEXT    NOT NULL,
    project         TEXT,
    completed_json  TEXT    NOT NULL DEFAULT '[]',
    in_progress_json TEXT   NOT NULL DEFAULT '[]',
    pending_json    TEXT    NOT NULL DEFAULT '[]',
    blockers_json   TEXT    NOT NULL DEFAULT '[]',
    llm_mode        TEXT    NOT NULL DEFAULT 'mock',
    created_at      TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS report_vectors (
    report_id      INTEGER PRIMARY KEY REFERENCES reports(id) ON DELETE CASCADE,
    chunk_text     TEXT NOT NULL,
    embedding_json TEXT,
    tokens_json    TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER REFERENCES users(id) ON DELETE SET NULL,
    session_id     TEXT,
    role           TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content        TEXT NOT NULL,
    citations_json TEXT,
    created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reports_user ON reports(user_id);
CREATE INDEX IF NOT EXISTS idx_reports_session ON reports(session_id);
CREATE INDEX IF NOT EXISTS idx_chat_user ON chat_messages(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_messages(session_id, created_at);
"""

LIST_COLUMNS = ("completed", "in_progress", "pending", "blockers")


def utc_now() -> str:
    """Millisecond ISO-8601 UTC timestamp so ordering stays stable."""
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    return stamp.replace("+00:00", "Z")


def connect() -> sqlite3.Connection:
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.database_path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.execute("PRAGMA user_version = 1")


def report_count() -> int:
    with db() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0])


def is_empty() -> bool:
    with db() as conn:
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        reports = conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    return users == 0 and reports == 0


# --------------------------------------------------------------------------- users


def get_user_by_email(email: str) -> sqlite3.Row | None:
    with db() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
        ).fetchone()


def get_user(user_id: int) -> sqlite3.Row | None:
    with db() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def create_user(name: str, email: str, password_hash: str, role: str) -> sqlite3.Row:
    with db() as conn:
        cursor = conn.execute(
            "INSERT INTO users (name, email, password_hash, role, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (name.strip(), email.strip().lower(), password_hash, role, utc_now()),
        )
        return conn.execute(
            "SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()


def user_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
    }


# --------------------------------------------------------------------------- reports


def save_report(
    *,
    user_id: int | None,
    session_id: str | None,
    report_text: str,
    analysis: dict[str, Any],
    llm_mode: str,
    source_type: str = "text",
    source_filename: str | None = None,
) -> int:
    with db() as conn:
        cursor = conn.execute(
            "INSERT INTO reports (user_id, session_id, source_type, source_filename,"
            " report_text, project, completed_json, in_progress_json, pending_json,"
            " blockers_json, llm_mode, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                session_id,
                source_type,
                source_filename,
                report_text,
                analysis.get("project"),
                json.dumps(analysis["completed"], ensure_ascii=False),
                json.dumps(analysis["in_progress"], ensure_ascii=False),
                json.dumps(analysis["pending"], ensure_ascii=False),
                json.dumps(analysis["blockers"], ensure_ascii=False),
                llm_mode,
                utc_now(),
            ),
        )
        return int(cursor.lastrowid)


def scope_clause(scope: dict[str, Any]) -> tuple[str, list[Any]]:
    """SQL predicate implementing the RBAC visibility rules."""
    if scope.get("role") == "admin":
        return "1 = 1", []
    if scope.get("role") == "technician":
        return (
            "(r.user_id = ? OR (r.user_id IS NULL AND r.session_id = ?))",
            [scope.get("user_id"), SEED_SESSION],
        )
    predicates = ["(r.user_id IS NULL AND r.session_id = ?)"]
    params: list[Any] = [SEED_SESSION]
    if scope.get("session_id"):
        predicates.append("(r.user_id IS NULL AND r.session_id = ?)")
        params.append(scope["session_id"])
    return "(" + " OR ".join(predicates) + ")", params


def serialize_report(row: sqlite3.Row) -> dict[str, Any]:
    def parse(column: str) -> list[str]:
        try:
            value = json.loads(row[column] or "[]")
        except json.JSONDecodeError:
            return []
        return [item for item in value if isinstance(item, str)]

    return {
        "id": row["id"],
        "project": row["project"],
        "completed": parse("completed_json"),
        "in_progress": parse("in_progress_json"),
        "pending": parse("pending_json"),
        "blockers": parse("blockers_json"),
        "source_type": row["source_type"],
        "source_filename": row["source_filename"],
        "llm_mode": row["llm_mode"],
        "created_at": row["created_at"],
        "owner_email": row["owner_email"] if "owner_email" in row.keys() else None,
        "user_id": row["user_id"],
        "is_seed": bool(row["user_id"] is None and row["session_id"] == SEED_SESSION),
    }


REPORT_SELECT = """
SELECT r.*, u.email AS owner_email
FROM reports r
LEFT JOIN users u ON u.id = r.user_id
"""


def list_reports(scope: dict[str, Any]) -> list[dict[str, Any]]:
    where, params = scope_clause(scope)
    with db() as conn:
        rows = conn.execute(
            f"{REPORT_SELECT} WHERE {where} ORDER BY r.created_at DESC, r.id DESC",
            params,
        ).fetchall()
    return [serialize_report(row) for row in rows]


def get_report(report_id: int, scope: dict[str, Any]) -> dict[str, Any] | None:
    where, params = scope_clause(scope)
    with db() as conn:
        row = conn.execute(
            f"{REPORT_SELECT} WHERE r.id = ? AND {where}", [report_id, *params]
        ).fetchone()
    return serialize_report(row) if row else None


def get_report_any(report_id: int) -> dict[str, Any] | None:
    """Unscoped lookup used to distinguish 404 from 403 on privileged actions."""
    return get_report(report_id, {"role": "admin"})


def get_report_text(report_id: int, scope: dict[str, Any]) -> dict[str, Any] | None:
    where, params = scope_clause(scope)
    with db() as conn:
        row = conn.execute(
            f"{REPORT_SELECT} WHERE r.id = ? AND {where}", [report_id, *params]
        ).fetchone()
    if row is None:
        return None
    report = serialize_report(row)
    report["report_text"] = row["report_text"]
    return report


def delete_report(report_id: int) -> None:
    with db() as conn:
        conn.execute("DELETE FROM reports WHERE id = ?", (report_id,))


def deletion_allowed(report: dict[str, Any], scope: dict[str, Any]) -> bool:
    role = scope.get("role")
    if role == "admin":
        return True
    if role != "technician":
        return False
    return report["user_id"] is not None and report["user_id"] == scope.get("user_id")


# ------------------------------------------------------------------ vectors / chat


def upsert_vector(
    report_id: int, chunk_text: str, tokens: dict[str, int], embedding: list[float] | None
) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO report_vectors (report_id, chunk_text, embedding_json,"
            " tokens_json, updated_at) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(report_id) DO UPDATE SET chunk_text = excluded.chunk_text,"
            " embedding_json = excluded.embedding_json, tokens_json = excluded.tokens_json,"
            " updated_at = excluded.updated_at",
            (
                report_id,
                chunk_text,
                json.dumps(embedding) if embedding else None,
                json.dumps(tokens, ensure_ascii=False),
                utc_now(),
            ),
        )


def vector_rows(scope: dict[str, Any]) -> list[sqlite3.Row]:
    where, params = scope_clause(scope)
    with db() as conn:
        return conn.execute(
            "SELECT r.*, v.chunk_text, v.embedding_json, v.tokens_json"
            " FROM reports r JOIN report_vectors v ON v.report_id = r.id"
            f" WHERE {where}",
            params,
        ).fetchall()


def save_chat_message(
    *,
    user_id: int | None,
    session_id: str | None,
    role: str,
    content: str,
    citations: list[dict[str, Any]] | None = None,
) -> None:
    with db() as conn:
        conn.execute(
            "INSERT INTO chat_messages (user_id, session_id, role, content,"
            " citations_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                user_id,
                session_id,
                role,
                content,
                json.dumps(citations or [], ensure_ascii=False),
                utc_now(),
            ),
        )


def _chat_clause(scope: dict[str, Any]) -> tuple[str, list[Any]]:
    if scope.get("role") == "admin":
        return "1 = 1", []
    if scope.get("role") == "technician":
        return "user_id = ?", [scope.get("user_id")]
    if scope.get("session_id"):
        return "user_id IS NULL AND session_id = ?", [scope["session_id"]]
    return "1 = 0", []


def list_chat_messages(scope: dict[str, Any], limit: int = 200) -> list[dict[str, Any]]:
    where, params = _chat_clause(scope)
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM chat_messages WHERE "
            f"{where} ORDER BY created_at ASC, id ASC LIMIT ?",
            [*params, limit],
        ).fetchall()
    messages = []
    for row in rows:
        try:
            citations = json.loads(row["citations_json"] or "[]")
        except json.JSONDecodeError:
            citations = []
        messages.append(
            {
                "id": row["id"],
                "role": row["role"],
                "content": row["content"],
                "citations": citations,
                "created_at": row["created_at"],
            }
        )
    return messages


def recent_chat(scope: dict[str, Any], limit: int = 6) -> list[dict[str, Any]]:
    return list_chat_messages(scope)[-limit:]


def clear_chat_messages(scope: dict[str, Any]) -> int:
    where, params = _chat_clause(scope)
    with db() as conn:
        cursor = conn.execute(f"DELETE FROM chat_messages WHERE {where}", params)
        return int(cursor.rowcount)


def admin_overview() -> dict[str, Any]:
    reports = list_reports({"role": "admin"})
    total_tasks = 0
    completed_tasks = 0
    blockers_by_project: dict[str, list[str]] = {}
    for report in reports:
        counts = [len(report[key]) for key in ("completed", "in_progress", "pending")]
        total_tasks += sum(counts)
        completed_tasks += counts[0]
        for blocker in report["blockers"]:
            project = report["project"] or "Unspecified"
            bucket = blockers_by_project.setdefault(project, [])
            if blocker not in bucket:
                bucket.append(blocker)

    with db() as conn:
        users = conn.execute(
            "SELECT u.email, u.role, COUNT(r.id) AS report_count"
            " FROM users u LEFT JOIN reports r ON r.user_id = u.id"
            " GROUP BY u.id ORDER BY report_count DESC"
        ).fetchall()

    return {
        "total_reports": len(reports),
        "completion_ratio": round(completed_tasks / total_tasks, 3) if total_tasks else 0.0,
        "blockers_by_project": [
            {"project": project, "count": len(items), "blockers": items}
            for project, items in sorted(blockers_by_project.items())
        ],
        "reports_by_user": [
            {"email": row["email"], "role": row["role"], "count": row["report_count"]}
            for row in users
        ],
    }
