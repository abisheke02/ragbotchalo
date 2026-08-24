"""
SQLite database for:
- Document metadata tracking (what's ingested, file hashes)
- Chat session history (persists across restarts)
- Audit logs (who asked what, when)
"""
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "metadata.db"


def get_db() -> sqlite3.Connection:
    """Get database connection, create tables if needed."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # Better concurrent reads
    _create_tables(conn)
    return conn


def _create_tables(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            school_id TEXT NOT NULL,
            category TEXT DEFAULT '',
            file_hash TEXT NOT NULL,
            chunk_count INTEGER DEFAULT 0,
            file_size INTEGER DEFAULT 0,
            ingested_at TEXT NOT NULL,
            metadata_json TEXT DEFAULT '{}',
            UNIQUE(filename, school_id)
        );

        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            messages_json TEXT DEFAULT '[]',
            last_active TEXT NOT NULL,
            PRIMARY KEY(session_id)
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            session_id TEXT,
            school_id TEXT,
            role TEXT,
            question TEXT,
            answer TEXT,
            sources TEXT,
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0,
            confidence REAL DEFAULT 0.0
        );

        CREATE INDEX IF NOT EXISTS idx_docs_school ON documents(school_id);
        CREATE INDEX IF NOT EXISTS idx_docs_hash ON documents(file_hash);
        CREATE INDEX IF NOT EXISTS idx_audit_school ON audit_log(school_id);
        CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(timestamp);
    """)
    conn.commit()

    # Migrations: add columns if they don't exist (safe for existing DBs)
    _migrate(conn)


def _migrate(conn: sqlite3.Connection):
    """Add new columns to existing tables (no-op if already present)."""
    try:
        conn.execute("ALTER TABLE audit_log ADD COLUMN prompt_tokens INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass  # Column already exists
    try:
        conn.execute("ALTER TABLE audit_log ADD COLUMN completion_tokens INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass  # Column already exists
    # Feedback table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id TEXT NOT NULL,
            session_id TEXT,
            question TEXT NOT NULL,
            answer TEXT,
            rating INTEGER NOT NULL,
            comment TEXT DEFAULT '',
            created_at REAL NOT NULL
        )
    """)
    try:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_feedback_school ON feedback(school_id)")
    except Exception:
        pass
    conn.commit()


# ─── Document Tracking ───────────────────────────────────────

def get_document(conn: sqlite3.Connection, filename: str, school_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM documents WHERE filename = ? AND school_id = ?",
        (filename, school_id)
    ).fetchone()
    return dict(row) if row else None


def upsert_document(conn: sqlite3.Connection, filename: str, school_id: str,
                    file_hash: str, chunk_count: int, category: str = "",
                    file_size: int = 0, metadata: dict = None):
    conn.execute("""
        INSERT INTO documents (filename, school_id, file_hash, chunk_count, category, file_size, ingested_at, metadata_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(filename, school_id)
        DO UPDATE SET file_hash=?, chunk_count=?, category=?, file_size=?, ingested_at=?, metadata_json=?
    """, (
        filename, school_id, file_hash, chunk_count, category, file_size,
        datetime.utcnow().isoformat(), json.dumps(metadata or {}),
        file_hash, chunk_count, category, file_size,
        datetime.utcnow().isoformat(), json.dumps(metadata or {})
    ))
    conn.commit()


def delete_document(conn: sqlite3.Connection, filename: str, school_id: str):
    conn.execute(
        "DELETE FROM documents WHERE filename = ? AND school_id = ?",
        (filename, school_id)
    )
    conn.commit()


def list_documents(conn: sqlite3.Connection, school_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM documents WHERE school_id = ? ORDER BY ingested_at DESC",
        (school_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_all_tracked_files(conn: sqlite3.Connection, school_id: str) -> dict[str, str]:
    """Returns {filename: file_hash} for a school."""
    rows = conn.execute(
        "SELECT filename, file_hash FROM documents WHERE school_id = ?",
        (school_id,)
    ).fetchall()
    return {r["filename"]: r["file_hash"] for r in rows}


# ─── Session History ─────────────────────────────────────────

def get_session_history(conn: sqlite3.Connection, session_id: str) -> list[dict]:
    row = conn.execute(
        "SELECT messages_json FROM sessions WHERE session_id = ?",
        (session_id,)
    ).fetchone()
    if row:
        return json.loads(row["messages_json"])
    return []


def save_session_history(conn: sqlite3.Connection, session_id: str,
                         messages: list[dict], role: str = "user"):
    conn.execute("""
        INSERT INTO sessions (session_id, role, messages_json, last_active)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(session_id)
        DO UPDATE SET messages_json=?, last_active=?
    """, (
        session_id, role, json.dumps(messages), datetime.utcnow().isoformat(),
        json.dumps(messages), datetime.utcnow().isoformat()
    ))
    conn.commit()


def cleanup_old_sessions(conn: sqlite3.Connection, max_age_minutes: int = None):
    """Remove sessions inactive for more than max_age_minutes."""
    if max_age_minutes is None:
        from app.config import SESSION_TTL_HOURS
        max_age_minutes = SESSION_TTL_HOURS * 60 if SESSION_TTL_HOURS > 0 else 0
    if max_age_minutes <= 0:
        return  # 0 = never expire
    cutoff = (datetime.utcnow() - timedelta(minutes=max_age_minutes)).isoformat()
    conn.execute("DELETE FROM sessions WHERE last_active < ?", (cutoff,))
    conn.commit()


# ─── Audit Logging ───────────────────────────────────────────

def log_query(conn: sqlite3.Connection, session_id: str, school_id: str,
              role: str, question: str, answer: str, sources: list[str],
              confidence: float = 0.0,
              prompt_tokens: int = 0, completion_tokens: int = 0):
    conn.execute("""
        INSERT INTO audit_log (timestamp, session_id, school_id, role, question, answer, sources, confidence, prompt_tokens, completion_tokens)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.utcnow().isoformat(), session_id, school_id, role,
        question, answer, json.dumps(sources), confidence,
        prompt_tokens, completion_tokens
    ))
    conn.commit()


def get_document_count(conn: sqlite3.Connection, school_id: str = "") -> int:
    if school_id:
        row = conn.execute("SELECT COUNT(*) as c FROM documents WHERE school_id = ?", (school_id,)).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) as c FROM documents").fetchone()
    return row["c"]


def get_total_chunks(conn: sqlite3.Connection, school_id: str = "") -> int:
    if school_id:
        row = conn.execute("SELECT COALESCE(SUM(chunk_count), 0) as c FROM documents WHERE school_id = ?", (school_id,)).fetchone()
    else:
        row = conn.execute("SELECT COALESCE(SUM(chunk_count), 0) as c FROM documents").fetchone()
    return row["c"]


def get_recent_documents(conn: sqlite3.Connection, school_id: str, limit: int = 3) -> list[str]:
    rows = conn.execute(
        "SELECT filename FROM documents WHERE school_id = ? ORDER BY ingested_at DESC LIMIT ?",
        (school_id, limit)
    ).fetchall()
    return [r["filename"] for r in rows]


def get_conversation_stats(conn: sqlite3.Connection, school_id: str, since_ts: float) -> dict:
    """Get conversation statistics for a school since a timestamp."""
    from datetime import datetime
    since_iso = datetime.utcfromtimestamp(since_ts).isoformat()

    total = conn.execute(
        "SELECT COUNT(*) as c FROM audit_log WHERE school_id = ? AND timestamp >= ?",
        (school_id, since_iso)
    ).fetchone()

    unique_sessions = conn.execute(
        "SELECT COUNT(DISTINCT session_id) as c FROM audit_log WHERE school_id = ? AND timestamp >= ?",
        (school_id, since_iso)
    ).fetchone()

    avg_confidence = conn.execute(
        "SELECT AVG(confidence) as avg FROM audit_log WHERE school_id = ? AND timestamp >= ?",
        (school_id, since_iso)
    ).fetchone()

    return {
        "total_queries": total["c"] if total else 0,
        "unique_sessions": unique_sessions["c"] if unique_sessions else 0,
        "avg_confidence": round(avg_confidence["avg"], 3) if avg_confidence and avg_confidence["avg"] else 0,
    }


def get_token_usage(conn: sqlite3.Connection, school_id: str,
                    since_iso: str = "", until_iso: str = "") -> dict:
    """Get total token usage for a school, optionally within a date range."""
    query = "SELECT COALESCE(SUM(prompt_tokens), 0) as prompt, COALESCE(SUM(completion_tokens), 0) as completion FROM audit_log WHERE school_id = ?"
    params = [school_id]
    if since_iso:
        query += " AND timestamp >= ?"
        params.append(since_iso)
    if until_iso:
        query += " AND timestamp <= ?"
        params.append(until_iso)
    row = conn.execute(query, params).fetchone()
    prompt = row[0] if row else 0
    completion = row[1] if row else 0
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
    }


def get_top_users(conn: sqlite3.Connection, school_id: str,
                  limit: int = 5, since_iso: str = "") -> list[dict]:
    """Get top N most active users (by session_id / query count)."""
    query = """
        SELECT session_id, COUNT(*) as query_count,
               COALESCE(SUM(prompt_tokens + completion_tokens), 0) as total_tokens
        FROM audit_log
        WHERE school_id = ?
    """
    params = [school_id]
    if since_iso:
        query += " AND timestamp >= ?"
        params.append(since_iso)
    query += " GROUP BY session_id ORDER BY query_count DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    return [{"session_id": r[0], "query_count": r[1], "total_tokens": r[2]} for r in rows]


def get_audit_log(conn: sqlite3.Connection, school_id: str,
                  limit: int = 50, offset: int = 0) -> list[dict]:
    """Get query audit log for admin review."""
    rows = conn.execute(
        """SELECT session_id, question, answer, confidence, sources, timestamp
           FROM audit_log
           WHERE school_id = ?
           ORDER BY timestamp DESC
           LIMIT ? OFFSET ?""",
        (school_id, limit, offset)
    ).fetchall()

    return [
        {
            "session_id": r["session_id"],
            "question": r["question"],
            "answer_preview": r["answer"][:200] if r["answer"] else "",
            "confidence": r["confidence"],
            "sources": r["sources"],
            "timestamp": r["timestamp"],
        }
        for r in rows
    ]


# ─── Feedback ────────────────────────────────────────────────

def save_feedback(conn: sqlite3.Connection, school_id: str, session_id: str,
                  question: str, answer: str, rating: int, comment: str = "") -> int:
    """Save parent feedback (thumbs up/down). Returns feedback id."""
    import time
    cur = conn.execute("""
        INSERT INTO feedback (school_id, session_id, question, answer, rating, comment, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (school_id, session_id, question, answer, rating, comment, time.time()))
    conn.commit()
    return cur.lastrowid


def get_feedback(conn: sqlite3.Connection, school_id: str,
                 rating: int = None, limit: int = 50, offset: int = 0) -> list[dict]:
    """Get feedback entries. Optionally filter by rating (1=up, -1=down)."""
    query = "SELECT id, session_id, question, answer, rating, comment, created_at FROM feedback WHERE school_id = ?"
    params = [school_id]
    if rating is not None:
        query += " AND rating = ?"
        params.append(rating)
    query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    rows = conn.execute(query, params).fetchall()
    return [{
        "id": r[0], "session_id": r[1], "question": r[2],
        "answer_preview": r[3][:150] if r[3] else "",
        "rating": r[4], "comment": r[5], "created_at": r[6]
    } for r in rows]


def get_feedback_stats(conn: sqlite3.Connection, school_id: str) -> dict:
    """Get feedback summary stats."""
    row = conn.execute("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN rating = 1 THEN 1 ELSE 0 END) as thumbs_up,
            SUM(CASE WHEN rating = -1 THEN 1 ELSE 0 END) as thumbs_down
        FROM feedback WHERE school_id = ?
    """, (school_id,)).fetchone()
    total = row[0] if row else 0
    up = row[1] if row else 0
    down = row[2] if row else 0
    return {
        "total": total,
        "thumbs_up": up,
        "thumbs_down": down,
        "satisfaction_pct": round((up / total) * 100, 1) if total > 0 else 0,
    }
