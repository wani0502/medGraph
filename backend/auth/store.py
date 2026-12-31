import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

USER_SCOPED_EXPORT_ORDER = (
    "chats",
    "messages",
    "user_profile_facts",
    "health_reports",
    "checkup_log",
)

USER_SCOPED_DELETE_ORDER = (
    "messages",
    "user_profile_facts",
    "health_reports",
    "checkup_log",
    "chats",
)


def get_db_path() -> Path:
    raw = os.getenv("MEDGRAPH_DB_PATH", "data/agent_memory.db").strip()
    path = Path(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), timeout=15.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_auth_db() -> None:
    conn = _connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_users_email ON users (email)"
        )
        conn.commit()
    finally:
        conn.close()


def create_user(
    email: str,
    password_hash: str,
    full_name: str = "",
    user_id: str | None = None,
) -> dict:
    init_auth_db()
    normalized_email = email.strip().lower()
    resolved_id = user_id or uuid.uuid4().hex
    cleaned_name = full_name.strip()
    created_at = datetime.now(timezone.utc).isoformat()
    conn = _connect()
    try:
        conn.execute(
            """
            INSERT INTO users (id, email, password_hash, full_name, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (resolved_id, normalized_email, password_hash, cleaned_name, created_at),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError("An account with this email already exists.") from exc
    finally:
        conn.close()
    return {
        "id": resolved_id,
        "email": normalized_email,
        "full_name": cleaned_name,
        "is_active": True,
        "created_at": created_at,
    }


def get_user_by_email(email: str) -> dict | None:
    init_auth_db()
    normalized_email = email.strip().lower()
    conn = _connect()
    try:
        row = conn.execute(
            """
            SELECT id, email, password_hash, full_name, is_active, created_at
            FROM users
            WHERE email = ?
            """,
            (normalized_email,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "password_hash": row["password_hash"],
        "full_name": row["full_name"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def get_user_by_id(user_id: str) -> dict | None:
    init_auth_db()
    conn = _connect()
    try:
        row = conn.execute(
            """
            SELECT id, email, full_name, is_active, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def get_user_auth_by_id(user_id: str) -> dict | None:
    init_auth_db()
    conn = _connect()
    try:
        row = conn.execute(
            """
            SELECT id, email, password_hash, full_name, is_active, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "password_hash": row["password_hash"],
        "full_name": row["full_name"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def update_user_profile(user_id: str, full_name: str) -> dict | None:
    init_auth_db()
    cleaned_name = full_name.strip()
    conn = _connect()
    try:
        cur = conn.execute(
            "UPDATE users SET full_name = ? WHERE id = ?",
            (cleaned_name, user_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            """
            SELECT id, email, full_name, is_active, created_at
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "id": row["id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def update_user_password(user_id: str, password_hash: str) -> bool:
    init_auth_db()
    conn = _connect()
    try:
        cur = conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (password_hash, user_id),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _table_columns(conn: sqlite3.Connection, table_name: str) -> list[str]:
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    if exists is None:
        return []
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return [row["name"] for row in rows]


def _scope_clause(
    cols: list[str],
    user_id: str,
    chat_ids: list[str],
) -> tuple[str, tuple] | None:
    if "user_id" in cols:
        return "user_id = ?", (user_id,)
    if "session_id" in cols:
        return "session_id = ?", (user_id,)
    if "chat_id" in cols and chat_ids:
        placeholders = ", ".join("?" for _ in chat_ids)
        return f"chat_id IN ({placeholders})", tuple(chat_ids)
    return None


def _get_user_chat_ids(conn: sqlite3.Connection, user_id: str) -> list[str]:
    cols = _table_columns(conn, "chats")
    if not cols or "id" not in cols:
        return []
    clause = _scope_clause(cols, user_id, [])
    if clause is None:
        return []
    where_sql, params = clause
    rows = conn.execute(
        f"SELECT id FROM chats WHERE {where_sql}",
        params,
    ).fetchall()
    return [str(row["id"]) for row in rows]


def _serialize_value(value):
    if isinstance(value, (bytes, bytearray)):
        return f"<{len(value)} bytes>"
    return value


def export_user_records(user_id: str) -> dict[str, list[dict]]:
    init_auth_db()
    conn = _connect()
    try:
        chat_ids = _get_user_chat_ids(conn, user_id)
        exported: dict[str, list[dict]] = {}
        for table in USER_SCOPED_EXPORT_ORDER:
            cols = _table_columns(conn, table)
            if not cols:
                exported[table] = []
                continue
            clause = _scope_clause(cols, user_id, chat_ids)
            if clause is None:
                exported[table] = []
                continue
            where_sql, params = clause
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE {where_sql}",
                params,
            ).fetchall()
            exported[table] = [
                {key: _serialize_value(row[key]) for key in row.keys()}
                for row in rows
            ]
        return exported
    finally:
        conn.close()


def delete_user_and_data(user_id: str) -> dict[str, int]:
    init_auth_db()
    conn = _connect()
    try:
        chat_ids = _get_user_chat_ids(conn, user_id)
        counts: dict[str, int] = {}
        for table in USER_SCOPED_DELETE_ORDER:
            cols = _table_columns(conn, table)
            if not cols:
                counts[table] = 0
                continue
            clause = _scope_clause(cols, user_id, chat_ids)
            if clause is None:
                counts[table] = 0
                continue
            where_sql, params = clause
            cur = conn.execute(
                f"DELETE FROM {table} WHERE {where_sql}",
                params,
            )
            counts[table] = cur.rowcount if cur.rowcount != -1 else 0
        user_cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        counts["users"] = user_cur.rowcount if user_cur.rowcount != -1 else 0
        conn.commit()
        return counts
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()