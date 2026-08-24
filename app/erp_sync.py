"""
ERP circular/homework sync — pulls circulars and homework from the Chalo ERP
and indexes them into the same per-school LanceDB table as documents, tagged
with source_type so retrieval treats them the same way policies/circulars
already are.

The real ERP contract is not yet confirmed (see PROJECT_STATUS.md open
questions). This module assumes the following response shapes, modeled on
the PRD's field names — swap the parsing below once the real endpoint is
available; everything downstream (chunking, embedding, indexing, student
scoping) stays the same.

GET {ERP_BASE_URL}{ERP_CIRCULARS_ENDPOINT.format(school_id=...)}
  -> {"circulars": [
        {
          "circular_id": "CIRC2026001",
          "title": "Sports Day Notice",
          "body": "...",
          "issued_date": "01-08-2026",
          "expiry_date": "15-08-2026",
          "audience": {"classes": ["all"], "student_ids": ["all"]},
          "status": "active"
        }, ...
     ]}

GET {ERP_BASE_URL}{ERP_HOMEWORK_ENDPOINT.format(school_id=...)}
  -> {"homework": [
        {
          "homework_id": "HW2026001",
          "subject": "Mathematics",
          "title": "Chapter 5 Exercises",
          "instructions": "...",
          "assigned_date": "01-08-2026",
          "due_date": "05-08-2026",
          "class_id": "5",
          "section_id": "A",
          "student_ids": ["all"],
          "teacher_name": "Mrs. Sharma"
        }, ...
     ]}
"""
import httpx
from app.config import ERP_BASE_URL, ERP_CIRCULARS_ENDPOINT, ERP_HOMEWORK_ENDPOINT, ERP_TIMEOUT
from app.erp_client import is_erp_enabled
from app.ingest import embed_texts, get_table


def fetch_circulars(school_id: str) -> list[dict]:
    """Fetch active circulars for a school from the ERP. Empty list on failure or when disabled."""
    if not is_erp_enabled():
        return []
    url = f"{ERP_BASE_URL}{ERP_CIRCULARS_ENDPOINT.format(school_id=school_id)}"
    try:
        response = httpx.get(url, timeout=ERP_TIMEOUT)
        response.raise_for_status()
        return response.json().get("circulars", [])
    except Exception as e:
        print(f"[ERP Sync] Warning: Failed to fetch circulars for {school_id}: {e}")
        return []


def fetch_homework(school_id: str) -> list[dict]:
    """Fetch active homework for a school from the ERP. Empty list on failure or when disabled."""
    if not is_erp_enabled():
        return []
    url = f"{ERP_BASE_URL}{ERP_HOMEWORK_ENDPOINT.format(school_id=school_id)}"
    try:
        response = httpx.get(url, timeout=ERP_TIMEOUT)
        response.raise_for_status()
        return response.json().get("homework", [])
    except Exception as e:
        print(f"[ERP Sync] Warning: Failed to fetch homework for {school_id}: {e}")
        return []


def _circular_to_chunk_text(circular: dict) -> str:
    """Build one embeddable text blob from a circular; dates written out for the LLM's date reasoning."""
    parts = [circular.get("title", ""), circular.get("body", "")]
    if circular.get("issued_date"):
        parts.append(f"Issued date: {circular['issued_date']}")
    if circular.get("expiry_date"):
        parts.append(f"Expiry date: {circular['expiry_date']}")
    return "\n".join(p for p in parts if p)


def _homework_to_chunk_text(homework: dict) -> str:
    """Build one embeddable text blob from a homework item."""
    heading = f"{homework.get('subject', '')}: {homework.get('title', '')}".strip(": ")
    parts = [heading, homework.get("instructions", "")]
    if homework.get("assigned_date"):
        parts.append(f"Assigned date: {homework['assigned_date']}")
    if homework.get("due_date"):
        parts.append(f"Due date: {homework['due_date']}")
    if homework.get("teacher_name"):
        parts.append(f"Teacher: {homework['teacher_name']}")
    return "\n".join(p for p in parts if p)


def sync_circulars(school_id: str) -> int:
    """Fetch and (re)index all circulars for a school. Returns number indexed."""
    circulars = fetch_circulars(school_id)
    valid = [(c, _circular_to_chunk_text(c)) for c in circulars]
    valid = [(c, t) for c, t in valid if c.get("circular_id") and t.strip()]
    if not valid:
        return 0

    table = get_table(school_id)
    embeddings = embed_texts([t for _, t in valid])

    records = []
    for (circular, text), embedding in zip(valid, embeddings):
        source = circular["circular_id"]
        audience = circular.get("audience") or {}
        classes = audience.get("classes", ["all"])
        student_ids = audience.get("student_ids", ["all"])

        try:
            table.delete(f"source = '{source}'")
        except Exception:
            pass  # Table might be empty or circular not previously indexed

        records.append({
            "id": f"{school_id}_{source}_chunk_0",
            "text": text,
            "source": source,
            "school_id": school_id,
            "category": "circular",
            "classes": str(classes),
            "page": 0,
            "chunk_index": 0,
            "vector": embedding,
            "source_type": "circular",
            "student_ids": str(student_ids),
            "branch": '["all"]',
        })

    if records:
        table.add(records)
    return len(records)


def sync_homework(school_id: str) -> int:
    """Fetch and (re)index all homework for a school. Returns number indexed."""
    homework_items = fetch_homework(school_id)
    valid = [(h, _homework_to_chunk_text(h)) for h in homework_items]
    valid = [(h, t) for h, t in valid if h.get("homework_id") and t.strip()]
    if not valid:
        return 0

    table = get_table(school_id)
    embeddings = embed_texts([t for _, t in valid])

    records = []
    for (homework, text), embedding in zip(valid, embeddings):
        source = homework["homework_id"]
        class_id = homework.get("class_id", "")
        classes = [class_id] if class_id else ["all"]
        student_ids = homework.get("student_ids", ["all"])

        try:
            table.delete(f"source = '{source}'")
        except Exception:
            pass  # Table might be empty or homework not previously indexed

        records.append({
            "id": f"{school_id}_{source}_chunk_0",
            "text": text,
            "source": source,
            "school_id": school_id,
            "category": "homework",
            "classes": str(classes),
            "page": 0,
            "chunk_index": 0,
            "vector": embedding,
            "source_type": "homework",
            "student_ids": str(student_ids),
            "branch": '["all"]',
        })

    if records:
        table.add(records)
    return len(records)
