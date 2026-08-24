"""
FAQ Cache - reduces LLM load by serving cached answers for frequent questions.

Two layers:
1. Admin-managed FAQ: Exact Q&A pairs added via admin panel (highest priority)
2. Auto-cache: Frequently asked questions cached automatically after N hits

Matching is done via embedding cosine similarity (threshold: 0.92).
Cache is per-school.
"""
import time
import json
import sqlite3
import numpy as np
from dataclasses import dataclass, field
from app.config import SCHOOLS
from app import db


# --- Configuration ---
SIMILARITY_THRESHOLD = 0.92  # How similar a question must be to match cache
AUTO_CACHE_MIN_HITS = 1      # Auto-cache immediately (every Q&A pair is persisted)
CACHE_TTL_SECONDS = 7 * 24 * 3600  # 1 week TTL for auto-cached entries
MAX_CACHE_PER_SCHOOL = 200   # Max cached entries per school


@dataclass
class CacheEntry:
    """A single cached FAQ entry."""
    question: str
    answer: str
    embedding: list[float]
    school_id: str
    is_admin_managed: bool = False  # True = added by admin, never expires
    category: str = ""
    class_context: str = ""  # Which class this answer was generated for ("" = class-agnostic/admin FAQ)
    hit_count: int = 0
    created_at: float = field(default_factory=time.time)
    last_hit_at: float = field(default_factory=time.time)


class FAQCache:
    """In-memory FAQ cache with SQLite persistence."""

    def __init__(self, db_conn: sqlite3.Connection):
        self.conn = db_conn
        self._cache: dict[str, list[CacheEntry]] = {}  # school_id → entries
        self._ensure_table()
        self._load_from_db()

    def _ensure_table(self):
        """Create FAQ table if not exists."""
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS faq_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                school_id TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                is_admin_managed INTEGER DEFAULT 0,
                category TEXT DEFAULT '',
                class_context TEXT DEFAULT '',
                hit_count INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                last_hit_at REAL NOT NULL,
                UNIQUE(school_id, question, class_context)
            )
        """)
        self.conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_faq_school ON faq_cache(school_id)
        """)
        self.conn.commit()
        self._migrate_class_context()

    def _migrate_class_context(self):
        """
        Tables created before class_context existed have UNIQUE(school_id, question)
        only — a class-5 and class-8 answer to the same-worded question would
        silently overwrite each other. SQLite can't ALTER a UNIQUE constraint, so
        rebuild the table if the old constraint is still in place.
        """
        row = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='faq_cache'"
        ).fetchone()
        if row and row[0] and "class_context" in row[0]:
            return  # Already migrated (fresh table already has the new constraint)

        try:
            self.conn.execute("ALTER TABLE faq_cache ADD COLUMN class_context TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass  # Column already exists, just the constraint is stale

        self.conn.executescript("""
            ALTER TABLE faq_cache RENAME TO faq_cache_old;
            CREATE TABLE faq_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                school_id TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                is_admin_managed INTEGER DEFAULT 0,
                category TEXT DEFAULT '',
                class_context TEXT DEFAULT '',
                hit_count INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                last_hit_at REAL NOT NULL,
                UNIQUE(school_id, question, class_context)
            );
            INSERT INTO faq_cache (school_id, question, answer, embedding_json, is_admin_managed,
                                   category, class_context, hit_count, created_at, last_hit_at)
            SELECT school_id, question, answer, embedding_json, is_admin_managed,
                   category, COALESCE(class_context, ''), hit_count, created_at, last_hit_at
            FROM faq_cache_old;
            DROP TABLE faq_cache_old;
            CREATE INDEX IF NOT EXISTS idx_faq_school ON faq_cache(school_id);
        """)
        self.conn.commit()

    def _promote_to_auto_faq(self, entry: CacheEntry):
        """Promote a frequently-asked question (3+ hits) to auto_faqs table with 'popular' tag."""
        try:
            from app.faq_generator import ensure_auto_faq_table
            ensure_auto_faq_table(self.conn)
            self.conn.execute("""
                INSERT OR IGNORE INTO auto_faqs
                (school_id, question, answer, source_file, classes, category, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                entry.school_id,
                entry.question,
                entry.answer,
                "popular",          # source_file = "popular" to distinguish
                '["all"]',
                "popular",          # category = "popular" tag
                time.time()
            ))
            self.conn.commit()
            print(f"[FAQ Cache] Promoted to auto_faqs (popular): {entry.question[:50]}...")
        except Exception as e:
            print(f"[FAQ Cache] Failed to promote: {e}")
    def _load_from_db(self):
        """Load all cached entries from SQLite into memory."""
        try:
            rows = self.conn.execute(
                "SELECT school_id, question, answer, embedding_json, is_admin_managed, "
                "hit_count, created_at, last_hit_at, category, id, class_context FROM faq_cache"
            ).fetchall()
        except Exception:
            # Fallback: category/class_context columns might not exist in old databases
            rows = self.conn.execute(
                "SELECT school_id, question, answer, embedding_json, is_admin_managed, "
                "hit_count, created_at, last_hit_at, '' as category, id, '' as class_context FROM faq_cache"
            ).fetchall()

        for row in rows:
            school_id = row[0]
            entry = CacheEntry(
                question=row[1],
                answer=row[2],
                embedding=json.loads(row[3]),
                school_id=school_id,
                is_admin_managed=bool(row[4]),
                hit_count=row[5],
                created_at=row[6],
                last_hit_at=row[7],
                category=row[8] if row[8] else "",
                class_context=row[10] if row[10] else "",
            )
            entry._db_id = row[9]  # Store DB id on the entry
            if school_id not in self._cache:
                self._cache[school_id] = []
            self._cache[school_id].append(entry)

    def lookup(self, query_embedding: list[float], school_id: str, class_context: str = "") -> str | None:
        """
        Check if a similar question is in cache.
        Returns cached answer if found (similarity > threshold), else None.

        class_context scopes the match to the requesting parent's class — an
        answer cached for one class must never be replayed to a different
        class, since it may be wrong (or reveal something) for them. Entries
        with no class_context (admin FAQs, genuinely class-agnostic answers)
        match anyone.
        """
        entries = self._cache.get(school_id, [])
        if not entries:
            return None

        query_vec = np.array(query_embedding, dtype=np.float32)
        query_norm = np.linalg.norm(query_vec)
        if query_norm == 0:
            return None

        best_score = 0.0
        best_entry = None

        for entry in entries:
            # Skip expired auto-cache entries
            if not entry.is_admin_managed:
                if time.time() - entry.created_at > CACHE_TTL_SECONDS:
                    continue

            # Skip entries scoped to a different class than the requester's
            if entry.class_context and entry.class_context != class_context:
                continue

            entry_vec = np.array(entry.embedding, dtype=np.float32)
            entry_norm = np.linalg.norm(entry_vec)
            if entry_norm == 0:
                continue

            # Cosine similarity
            similarity = float(np.dot(query_vec, entry_vec) / (query_norm * entry_norm))

            if similarity > best_score:
                best_score = similarity
                best_entry = entry

        if best_score >= SIMILARITY_THRESHOLD and best_entry:
            # Update hit count
            best_entry.hit_count += 1
            best_entry.last_hit_at = time.time()
            self._persist_hit(best_entry)
            return best_entry.answer

        return None

    def record_question(self, question: str, answer: str,
                        embedding: list[float], school_id: str, class_context: str = ""):
        """
        Record a question+answer, scoped to the requester's class. If asked
        frequently (>= AUTO_CACHE_MIN_HITS), auto-cache it for future instant
        retrieval. A class-5 answer and a class-8 answer to a similar-sounding
        question are tracked as separate entries, never merged.
        """
        entries = self._cache.get(school_id, [])
        query_vec = np.array(embedding, dtype=np.float32)
        query_norm = np.linalg.norm(query_vec)
        if query_norm == 0:
            return

        # Check if similar question already tracked for this same class
        for entry in entries:
            if entry.class_context != class_context:
                continue
            entry_vec = np.array(entry.embedding, dtype=np.float32)
            entry_norm = np.linalg.norm(entry_vec)
            if entry_norm == 0:
                continue
            similarity = float(np.dot(query_vec, entry_vec) / (query_norm * entry_norm))
            if similarity >= SIMILARITY_THRESHOLD:
                entry.hit_count += 1
                entry.last_hit_at = time.time()
                entry.answer = answer  # Update with latest answer
                self._persist_hit(entry)
                # Auto-promote to auto_faqs after 3 hits
                if entry.hit_count == 3:
                    self._promote_to_auto_faq(entry)
                return

        # New question - add to tracking
        entry = CacheEntry(
            question=question,
            answer=answer,
            embedding=embedding,
            school_id=school_id,
            is_admin_managed=False,
            hit_count=1,
            class_context=class_context,
        )

        if school_id not in self._cache:
            self._cache[school_id] = []
        self._cache[school_id].append(entry)

        # Only persist to DB after MIN_HITS threshold (save DB writes)
        if entry.hit_count >= AUTO_CACHE_MIN_HITS:
            self._persist_entry(entry)

    def add_admin_faq(self, question: str, answer: str, embedding: list[float],
                      school_id: str, category: str = "") -> int:
        """Add an admin-managed FAQ entry (never expires). Returns DB id."""
        entry = CacheEntry(
            question=question,
            answer=answer,
            embedding=embedding,
            school_id=school_id,
            is_admin_managed=True,
            hit_count=0,
        )

        if school_id not in self._cache:
            self._cache[school_id] = []
        self._cache[school_id].append(entry)
        self._persist_entry(entry)
        # Return the DB id
        row = self.conn.execute(
            "SELECT id FROM faq_cache WHERE school_id = ? AND question = ?",
            (school_id, question)
        ).fetchone()
        db_id = row[0] if row else 0
        entry._db_id = db_id
        return db_id

    def remove_admin_faq(self, question: str, school_id: str) -> bool:
        """Remove an admin-managed FAQ entry."""
        entries = self._cache.get(school_id, [])
        for i, entry in enumerate(entries):
            if entry.question == question and entry.is_admin_managed:
                entries.pop(i)
                self.conn.execute(
                    "DELETE FROM faq_cache WHERE school_id = ? AND question = ?",
                    (school_id, question)
                )
                self.conn.commit()
                return True
        return False

    def list_admin_faqs(self, school_id: str) -> list[dict]:
        """List all admin-managed FAQ entries for a school."""
        entries = self._cache.get(school_id, [])
        return [
            {
                "question": e.question,
                "answer": e.answer,
                "hit_count": e.hit_count,
                "created_at": e.created_at,
            }
            for e in entries if e.is_admin_managed
        ]

    def get_stats(self, school_id: str) -> dict:
        """Get cache statistics for a school."""
        entries = self._cache.get(school_id, [])
        admin_count = sum(1 for e in entries if e.is_admin_managed)
        auto_count = sum(1 for e in entries if not e.is_admin_managed)
        total_hits = sum(e.hit_count for e in entries)
        return {
            "admin_faqs": admin_count,
            "auto_cached": auto_count,
            "total_entries": len(entries),
            "total_hits": total_hits,
        }

    def list_faqs(self, school_id: str, include_inactive: bool = False) -> list[dict]:
        """List all FAQ entries for a school (admin + auto-cached)."""
        entries = self._cache.get(school_id, [])
        now = time.time()
        result = []
        for i, e in enumerate(entries):
            is_active = e.is_admin_managed or (now - e.created_at < CACHE_TTL_SECONDS)
            if not include_inactive and not is_active:
                continue
            faq_id = getattr(e, '_db_id', None)
            if faq_id is None:
                # Fallback: query DB (should rarely happen)
                row = self.conn.execute(
                    "SELECT id FROM faq_cache WHERE school_id = ? AND question = ?",
                    (school_id, e.question)
                ).fetchone()
                faq_id = row[0] if row else -1
            if faq_id == -1:
                continue  # Skip entries not in DB (not yet persisted)
            result.append({
                "id": faq_id,
                "question": e.question,
                "answer": e.answer,
                "school_id": school_id,
                "category": getattr(e, 'category', ''),
                "is_admin_managed": e.is_admin_managed,
                "is_active": is_active,
                "hit_count": e.hit_count,
                "created_at": e.created_at,
                "last_hit_at": e.last_hit_at,
            })
        return result

    def update_faq(self, faq_id: int, question: str = None, answer: str = None,
                   category: str = None, is_active: bool = None,
                   embedding: list[float] = None) -> bool:
        """Update an FAQ entry by DB id."""
        row = self.conn.execute(
            "SELECT school_id, question FROM faq_cache WHERE id = ?", (faq_id,)
        ).fetchone()
        if not row:
            return False

        school_id, old_question = row[0], row[1]

        # Update in DB
        updates = []
        params = []
        if question is not None:
            updates.append("question = ?")
            params.append(question)
        if answer is not None:
            updates.append("answer = ?")
            params.append(answer)
        if embedding is not None:
            updates.append("embedding_json = ?")
            params.append(json.dumps(embedding))

        if updates:
            params.append(faq_id)
            self.conn.execute(
                f"UPDATE faq_cache SET {', '.join(updates)} WHERE id = ?", params
            )
            self.conn.commit()

        # Update in-memory cache
        entries = self._cache.get(school_id, [])
        for entry in entries:
            if entry.question == old_question:
                if question is not None:
                    entry.question = question
                if answer is not None:
                    entry.answer = answer
                if embedding is not None:
                    entry.embedding = embedding
                break

        return True

    def delete_faq(self, faq_id: int) -> bool:
        """Delete an FAQ entry by DB id."""
        row = self.conn.execute(
            "SELECT school_id, question FROM faq_cache WHERE id = ?", (faq_id,)
        ).fetchone()
        if not row:
            return False

        school_id, question = row[0], row[1]
        self.conn.execute("DELETE FROM faq_cache WHERE id = ?", (faq_id,))
        self.conn.commit()

        # Remove from memory
        entries = self._cache.get(school_id, [])
        self._cache[school_id] = [e for e in entries if e.question != question]
        return True

    def get_top_questions(self, school_id: str, limit: int = 20) -> list[dict]:
        """Get most frequently asked questions sorted by hit count."""
        entries = self._cache.get(school_id, [])
        sorted_entries = sorted(entries, key=lambda e: e.hit_count, reverse=True)[:limit]
        return [
            {"question": e.question, "answer": e.answer[:100], "hit_count": e.hit_count,
             "is_admin_managed": e.is_admin_managed, "last_hit_at": e.last_hit_at}
            for e in sorted_entries
        ]

    def clear_auto_cache(self, school_id: str) -> int:
        """Clear auto-cached entries (keeps admin-managed ones). Returns count cleared."""
        entries = self._cache.get(school_id, [])
        auto_count = sum(1 for e in entries if not e.is_admin_managed)
        self._cache[school_id] = [e for e in entries if e.is_admin_managed]
        self.conn.execute(
            "DELETE FROM faq_cache WHERE school_id = ? AND is_admin_managed = 0",
            (school_id,)
        )
        self.conn.commit()
        return auto_count

    def total_entries(self) -> int:
        """Total FAQ entries across all schools."""
        return sum(len(entries) for entries in self._cache.values())

    def cleanup_expired(self):
        """Remove expired auto-cache entries."""
        now = time.time()
        for school_id in list(self._cache.keys()):
            entries = self._cache[school_id]
            self._cache[school_id] = [
                e for e in entries
                if e.is_admin_managed or (now - e.created_at < CACHE_TTL_SECONDS)
            ]
        # Also clean DB
        self.conn.execute(
            "DELETE FROM faq_cache WHERE is_admin_managed = 0 AND ? - created_at > ?",
            (now, CACHE_TTL_SECONDS)
        )
        self.conn.commit()

    def _persist_entry(self, entry: CacheEntry):
        """Save or update an entry in SQLite."""
        self.conn.execute("""
            INSERT OR REPLACE INTO faq_cache
            (school_id, question, answer, embedding_json, is_admin_managed,
             class_context, hit_count, created_at, last_hit_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            entry.school_id, entry.question, entry.answer,
            json.dumps(entry.embedding), int(entry.is_admin_managed),
            entry.class_context, entry.hit_count, entry.created_at, entry.last_hit_at
        ))
        self.conn.commit()

    def _persist_hit(self, entry: CacheEntry):
        """Update hit count in DB."""
        self.conn.execute("""
            UPDATE faq_cache SET hit_count = ?, last_hit_at = ?
            WHERE school_id = ? AND question = ? AND class_context = ?
        """, (entry.hit_count, entry.last_hit_at, entry.school_id, entry.question, entry.class_context))
        self.conn.commit()
