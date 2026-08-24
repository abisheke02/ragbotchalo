"""
Auto FAQ Generator - Creates FAQ pairs from ingested documents.

When a document is ingested, this module:
1. Takes the extracted text (or chunks)
2. Asks the LLM to generate relevant Q&A pairs
3. Tags them with class/category from document metadata
4. Stores them in a separate table (auto_faqs) with metadata for filtering

These are shown to parents as "quick questions" filtered by their class/section.
"""
import json
import re
import sqlite3
import time
import httpx
from app.config import LLM_URL, SCHOOLS


# ─── Database ────────────────────────────────────────────────────────────────

def ensure_auto_faq_table(conn: sqlite3.Connection):
    """Create the auto-generated FAQ table if it doesn't exist."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS auto_faqs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            school_id TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            source_file TEXT NOT NULL,
            classes TEXT DEFAULT '["all"]',
            category TEXT DEFAULT 'general',
            created_at REAL NOT NULL,
            is_active INTEGER DEFAULT 1,
            expires_at TEXT DEFAULT NULL,
            UNIQUE(school_id, question)
        );
        CREATE INDEX IF NOT EXISTS idx_auto_faq_school ON auto_faqs(school_id);
        CREATE INDEX IF NOT EXISTS idx_auto_faq_class ON auto_faqs(classes);
    """)
    conn.commit()
    # Migration: add expires_at column if missing (for existing databases)
    try:
        conn.execute("ALTER TABLE auto_faqs ADD COLUMN expires_at TEXT DEFAULT NULL")
        conn.commit()
    except Exception:
        pass  # Column already exists


# ─── FAQ Generation from Document ────────────────────────────────────────────

def generate_faqs_from_text(text: str, filename: str, school_id: str,
                            metadata: dict) -> list[dict]:
    """
    Use LLM to generate 3-5 FAQ pairs from document text.
    
    Args:
        text: Full document text
        filename: Source filename
        school_id: School identifier
        metadata: Dict with 'classes' and 'category' from ingestion
    
    Returns:
        List of {question, answer, classes, category, source_file}
    """
    # Take first 2000 chars for generation (enough context, not too expensive)
    sample = text[:2000]
    classes = metadata.get("classes", ["all"])
    category = metadata.get("category", "general")

    school_name = SCHOOLS.get(school_id, {}).get("name", "the school")

    prompt = f"""You are generating FAQs for parents of {school_name}. Today's date is {time.strftime('%Y-%m-%d')}. Read this school document and create 3-5 question-answer pairs that parents would commonly ask about.

Document: {filename}
Category: {category}
Applicable classes: {json.dumps(classes)}

Document content:
---
{sample}
---

Important: All dates in these documents follow Indian format (DD-MM-YYYY or DD/MM/YYYY). For example, 07-04-2026 = 7th April 2026 (NOT July 4th). Always interpret and display dates in written format (e.g., "7th April 2026").

Rules:
1. Questions should be natural - how a parent would phrase it (informal, simple)
2. Answers should be concise (1-3 sentences max), factual, from the document only
3. Don't generate questions about things NOT in the document
4. Focus on: dates, fees, rules, timings, deadlines, important notices
5. If the document mentions specific classes, make the questions class-specific
6. If a FAQ is about a specific event/date/deadline, include "expires_on" with a date (YYYY-MM-DD) — set it to the day AFTER the event. If the FAQ is about a general rule/policy with no date, omit "expires_on".
7. If the document mentions a specific past date/event, skip that one item only — still generate FAQs about general rules, timings, fees, and policies from the same document.

Respond ONLY with a JSON array. No other text.
Format:
[
  {{"question": "...", "answer": "...", "expires_on": "2026-06-20"}},
  {{"question": "...", "answer": "..."}},
  {{"question": "...", "answer": "...", "expires_on": "2026-07-01"}}
]"""

    try:
        response = httpx.post(
            LLM_URL,
            json={
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 1024
            },
            timeout=60.0
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]

        print(f"[FAQ Gen] LLM raw response for {filename}: {content[:500]}")

        # Parse JSON from response
        if "```" in content:
            content = content.split("```")[1].strip()
            if content.startswith("json"):
                content = content[4:].strip()

        # Find JSON array
        match = re.search(r'\[.*\]', content, re.DOTALL)
        if not match:
            print(f"[FAQ Gen] No JSON array found in LLM response for {filename}")
            return []

        faqs_raw = json.loads(match.group())

        # Build FAQ entries with metadata
        faqs = []
        for item in faqs_raw:
            if isinstance(item, dict) and item.get("question") and item.get("answer"):
                faqs.append({
                    "question": item["question"].strip(),
                    "answer": item["answer"].strip(),
                    "expires_on": item.get("expires_on", None),
                    "classes": classes,
                    "category": category,
                    "source_file": filename,
                    "school_id": school_id,
                })

        return faqs[:5]  # Cap at 5

    except Exception as e:
        print(f"[FAQ Generator] Error generating FAQs for {filename}: {e}")
        return []


# ─── Store Generated FAQs ────────────────────────────────────────────────────

def store_auto_faqs(conn: sqlite3.Connection, faqs: list[dict]):
    """Store auto-generated FAQs in the database. Skips duplicates."""
    ensure_auto_faq_table(conn)
    stored = 0
    for faq in faqs:
        try:
            conn.execute("""
                INSERT OR IGNORE INTO auto_faqs
                (school_id, question, answer, source_file, classes, category, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                faq["school_id"],
                faq["question"],
                faq["answer"],
                faq["source_file"],
                json.dumps(faq["classes"]),
                faq["category"],
                time.time(),
                faq.get("expires_on", None)
            ))
            stored += 1
        except sqlite3.IntegrityError:
            pass  # Duplicate question - skip
    conn.commit()
    return stored


# ─── Retrieve FAQs for a Parent (Filtered by Class) ─────────────────────────

def get_faqs_for_parent(conn: sqlite3.Connection, school_id: str,
                        parent_class: str = "", limit: int = 10) -> list[dict]:
    """
    Get auto-generated FAQs relevant to a parent's child class.
    Returns FAQs where classes contains "all" OR the parent's class.
    Excludes expired FAQs (where expires_at is in the past).
    """
    ensure_auto_faq_table(conn)

    rows = conn.execute("""
        SELECT id, question, answer, category, source_file, classes, expires_at
        FROM auto_faqs
        WHERE school_id = ? AND is_active = 1
        ORDER BY created_at DESC
        LIMIT ?
    """, (school_id, limit * 3)).fetchall()  # Fetch extra, then filter

    from datetime import date
    today_str = date.today().isoformat()

    results = []
    for row in rows:
        classes = json.loads(row[5]) if row[5] else ["all"]
        expires_at = row[6] if len(row) > 6 else None

        # Skip expired FAQs
        if expires_at and expires_at < today_str:
            continue

        # Filter: show if "all" or matches parent's class
        if "all" in classes or not parent_class or parent_class in classes:
            results.append({
                "id": row[0],
                "question": row[1],
                "answer": row[2],
                "category": row[3],
                "source_file": row[4],
                "classes": classes,
            })

        if len(results) >= limit:
            break

    return results


# ─── Delete FAQs for a Removed Document ──────────────────────────────────────

def delete_faqs_for_file(conn: sqlite3.Connection, filename: str, school_id: str):
    """Remove all auto-generated FAQs from a deleted/replaced document."""
    ensure_auto_faq_table(conn)
    conn.execute(
        "DELETE FROM auto_faqs WHERE source_file = ? AND school_id = ?",
        (filename, school_id)
    )
    conn.commit()


# ─── Ingest Hook (call after document ingestion) ─────────────────────────────

def on_document_ingested(text: str, filename: str, school_id: str,
                         metadata: dict, conn: sqlite3.Connection) -> int:
    """
    Hook called after a document is successfully ingested.
    Generates FAQs and stores them.
    Returns number of FAQs created.
    """
    # Remove old FAQs for this file (in case of re-ingestion)
    delete_faqs_for_file(conn, filename, school_id)

    # Generate new FAQs
    faqs = generate_faqs_from_text(text, filename, school_id, metadata)
    if not faqs:
        return 0

    # Store
    stored = store_auto_faqs(conn, faqs)
    print(f"[FAQ Generator] Created {stored} FAQs from {filename} ({school_id})")
    return stored
