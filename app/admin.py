"""
Admin API endpoints - FAQ management, analytics, audit logs.

All admin endpoints require X-API-Key authentication (admin-only).
JWT tokens from parent app do NOT have admin access.
"""
from fastapi import APIRouter, HTTPException, Depends, Request, UploadFile, File
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional
import io
import json
import time
from datetime import datetime, timezone

from app.config import ADMIN_API_KEY
from app.faq_cache import FAQCache
from app.ingest import embed_texts
from app.faq_generator import get_faqs_for_parent, ensure_auto_faq_table
from app.email_alerts import get_email_config, update_email_config, ENABLED as EMAIL_ENABLED


router = APIRouter(prefix="/admin", tags=["admin"])


# ─── Admin Auth ─────────────────────────────────────────────────────

def require_admin(request: Request):
    """Only admin API key holders can access admin endpoints — a separate
    key from the parent-chat one, so a leaked chat key can't reach these."""
    key = request.headers.get("X-API-Key", "")
    if not key or key != ADMIN_API_KEY:
        raise HTTPException(status_code=403, detail="Admin access required")


# ─── Request/Response Models ────────────────────────────────────────

class FAQCreateRequest(BaseModel):
    question: str
    answer: str
    school_id: str
    category: Optional[str] = ""


class FAQUpdateRequest(BaseModel):
    question: Optional[str] = None
    answer: Optional[str] = None
    category: Optional[str] = None
    is_active: Optional[bool] = None


class FAQResponse(BaseModel):
    id: int
    question: str
    answer: str
    school_id: str
    category: str
    is_active: bool
    hit_count: int


# ─── FAQ CRUD Endpoints ─────────────────────────────────────────────

@router.get("/faq/{school_id}", dependencies=[Depends(require_admin)])
async def list_faqs(school_id: str, include_inactive: bool = False):
    """List all FAQ entries for a school."""
    from app.main import _faq_cache
    faqs = _faq_cache.list_faqs(school_id, include_inactive=include_inactive)
    return {"school_id": school_id, "faqs": faqs, "count": len(faqs)}


@router.post("/faq", dependencies=[Depends(require_admin)], status_code=201)
async def create_faq(req: FAQCreateRequest):
    """Create a new admin-managed FAQ entry."""
    from app.main import _faq_cache

    # Generate embedding for the question
    embedding = embed_texts([req.question])[0]

    faq_id = _faq_cache.add_admin_faq(
        question=req.question,
        answer=req.answer,
        school_id=req.school_id,
        embedding=embedding,
        category=req.category
    )
    return {"id": faq_id, "status": "created"}


@router.put("/faq/{faq_id}", dependencies=[Depends(require_admin)])
async def update_faq(faq_id: int, req: FAQUpdateRequest):
    """Update an existing FAQ entry."""
    from app.main import _faq_cache

    # If question changed, regenerate embedding
    embedding = None
    if req.question:
        embedding = embed_texts([req.question])[0]

    success = _faq_cache.update_faq(
        faq_id=faq_id,
        question=req.question,
        answer=req.answer,
        category=req.category,
        is_active=req.is_active,
        embedding=embedding
    )
    if not success:
        raise HTTPException(status_code=404, detail=f"FAQ {faq_id} not found")
    return {"id": faq_id, "status": "updated"}


@router.delete("/faq/{faq_id}", dependencies=[Depends(require_admin)])
async def delete_faq(faq_id: int):
    """Delete an FAQ entry."""
    from app.main import _faq_cache
    success = _faq_cache.delete_faq(faq_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"FAQ {faq_id} not found")
    return {"id": faq_id, "status": "deleted"}


# ─── Analytics Endpoints ────────────────────────────────────────────

@router.get("/analytics/{school_id}", dependencies=[Depends(require_admin)])
async def get_analytics(school_id: str, days: int = 7):
    """Get chat analytics for a school (top questions, usage stats)."""
    from app.main import _faq_cache, _conn
    from app import db

    # Get FAQ stats (top cached questions)
    faq_stats = _faq_cache.get_stats(school_id)

    # Get conversation stats from DB
    since_ts = time.time() - (days * 86400)
    conv_stats = db.get_conversation_stats(_conn, school_id, since_ts)

    return {
        "school_id": school_id,
        "period_days": days,
        "faq_cache": faq_stats,
        "conversations": conv_stats,
    }


@router.get("/analytics/{school_id}/tokens", dependencies=[Depends(require_admin)])
async def get_token_usage(school_id: str, since: str = "", until: str = ""):
    """Get total token usage for a school, optionally filtered by date range.
    Dates in ISO format: YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS"""
    from app.main import _conn
    from app import db
    usage = db.get_token_usage(_conn, school_id, since_iso=since, until_iso=until)
    return {
        "school_id": school_id,
        "since": since or "all time",
        "until": until or "now",
        **usage,
    }


@router.get("/analytics/{school_id}/top-users", dependencies=[Depends(require_admin)])
async def get_top_users(school_id: str, limit: int = 5, days: int = 30):
    """Get top N most active users (by query count) in the last N days."""
    from app.main import _conn
    from app import db
    since_iso = (datetime.utcfromtimestamp(time.time() - days * 86400)).isoformat() if days > 0 else ""
    users = db.get_top_users(_conn, school_id, limit=limit, since_iso=since_iso)
    return {"school_id": school_id, "period_days": days, "top_users": users, "count": len(users)}


@router.get("/analytics/{school_id}/top-questions", dependencies=[Depends(require_admin)])
async def get_top_questions(school_id: str, limit: int = 20):
    """Get most frequently asked questions."""
    from app.main import _faq_cache
    top = _faq_cache.get_top_questions(school_id, limit=limit)
    return {"school_id": school_id, "top_questions": top, "count": len(top)}


# ─── Audit Log ──────────────────────────────────────────────────────

@router.get("/audit/{school_id}", dependencies=[Depends(require_admin)])
async def get_audit_log(school_id: str, limit: int = 50, offset: int = 0):
    """Get admin audit log entries."""
    from app.main import _conn
    from app import db

    logs = db.get_audit_log(_conn, school_id, limit=limit, offset=offset)
    return {
        "school_id": school_id,
        "entries": logs,
        "count": len(logs),
        "offset": offset,
    }


# ─── Cache Management ───────────────────────────────────────────────

@router.post("/faq/{school_id}/clear-cache", dependencies=[Depends(require_admin)])
async def clear_faq_cache(school_id: str):
    """Clear auto-cached FAQ entries (keeps admin-managed FAQs)."""
    from app.main import _faq_cache
    cleared = _faq_cache.clear_auto_cache(school_id)
    return {"school_id": school_id, "cleared_count": cleared}


# ─── Auto-Generated FAQs (from documents) ────────────────────────────────────

@router.get("/auto-faqs/{school_id}", dependencies=[Depends(require_admin)])
async def list_auto_faqs(school_id: str):
    """List all auto-generated FAQs for a school."""
    from app.main import _conn
    ensure_auto_faq_table(_conn)
    rows = _conn.execute("""
        SELECT id, question, answer, source_file, classes, category, created_at, is_active, expires_at
        FROM auto_faqs WHERE school_id = ? ORDER BY created_at DESC
    """, (school_id,)).fetchall()
    faqs = [{
        "id": r[0], "question": r[1], "answer": r[2],
        "source_file": r[3], "classes": r[4], "category": r[5],
        "created_at": r[6], "is_active": bool(r[7]),
        "expires_at": r[8] if len(r) > 8 else None
    } for r in rows]
    return {"school_id": school_id, "auto_faqs": faqs, "count": len(faqs)}


class AutoFaqUpdateRequest(BaseModel):
    question: Optional[str] = None
    answer: Optional[str] = None
    category: Optional[str] = None
    classes: Optional[str] = None
    expires_at: Optional[str] = None  # ISO date string (YYYY-MM-DD) or empty string to clear
    is_active: Optional[bool] = None


@router.put("/auto-faqs/{faq_id}", dependencies=[Depends(require_admin)])
async def update_auto_faq(faq_id: int, req: AutoFaqUpdateRequest):
    """Edit an auto-generated FAQ (rephrase question or answer)."""
    from app.main import _conn
    updates = []
    params = []
    if req.question is not None:
        updates.append("question = ?")
        params.append(req.question)
    if req.answer is not None:
        updates.append("answer = ?")
        params.append(req.answer)
    if req.category is not None:
        updates.append("category = ?")
        params.append(req.category)
    if req.classes is not None:
        updates.append("classes = ?")
        params.append(req.classes)
    if req.expires_at is not None:
        # Empty string clears expiry (never expires), otherwise set date
        updates.append("expires_at = ?")
        params.append(req.expires_at if req.expires_at else None)
    if req.is_active is not None:
        updates.append("is_active = ?")
        params.append(1 if req.is_active else 0)
    if not updates:
        return {"id": faq_id, "status": "no changes"}
    params.append(faq_id)
    _conn.execute(f"UPDATE auto_faqs SET {', '.join(updates)} WHERE id = ?", params)
    _conn.commit()
    return {"id": faq_id, "status": "updated"}


@router.delete("/auto-faqs/{faq_id}", dependencies=[Depends(require_admin)])
async def delete_auto_faq(faq_id: int):
    """Delete an auto-generated FAQ."""
    from app.main import _conn
    _conn.execute("DELETE FROM auto_faqs WHERE id = ?", (faq_id,))
    _conn.commit()
    return {"id": faq_id, "status": "deleted"}


@router.get("/health", dependencies=[Depends(require_admin)])
async def admin_health():
    """Detailed health check with cache stats and system info."""
    from app.main import _faq_cache, _conn
    from app import db
    import os

    return {
        "status": "healthy",
        "faq_cache_size": _faq_cache.total_entries(),
        "database_connected": _conn is not None,
        "pid": os.getpid(),
        "uptime_approx": time.time(),
    }


# ─── FAQ Excel Export ─────────────────────────────────────────────────────────

@router.get("/faq/{school_id}/export", dependencies=[Depends(require_admin)])
async def export_faqs_excel(school_id: str):
    """Export all FAQs as an Excel (.xlsx) file for download."""
    from app.main import _faq_cache
    import openpyxl

    faqs = _faq_cache.list_faqs(school_id, include_inactive=True)

    # Create workbook
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "FAQs"

    # Header row
    headers = ["ID", "Question", "Answer", "Category", "Type", "Active", "Hit Count"]
    ws.append(headers)

    # Style headers bold
    for cell in ws[1]:
        cell.font = openpyxl.styles.Font(bold=True)

    # Data rows
    for faq in faqs:
        ws.append([
            faq.get("id", ""),
            faq.get("question", ""),
            faq.get("answer", ""),
            faq.get("category", ""),
            faq.get("type", "admin"),
            "Yes" if faq.get("is_active", True) else "No",
            faq.get("hit_count", 0),
        ])

    # Auto-width columns
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 60)

    # Save to buffer
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    filename = f"faqs_{school_id}_{int(time.time())}.xlsx"
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# ─── FAQ Excel Import ─────────────────────────────────────────────────────────

@router.post("/faq/{school_id}/import", dependencies=[Depends(require_admin)])
async def import_faqs_excel(school_id: str, file: UploadFile = File(...)):
    """
    Import FAQs from an Excel (.xlsx) file.
    Expected columns: Question, Answer, Category (optional).
    Skips rows where Question or Answer is empty.
    """
    from app.main import _faq_cache
    import openpyxl

    if not file.filename.endswith(('.xlsx', '.xls')):
        raise HTTPException(status_code=400, detail="Only .xlsx files are supported")

    # Read uploaded file
    content = await file.read()
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb.active

    # Find column indices from header row
    headers = [str(cell.value or "").strip().lower() for cell in ws[1]]
    q_col = headers.index("question") if "question" in headers else None
    a_col = headers.index("answer") if "answer" in headers else None
    cat_col = headers.index("category") if "category" in headers else None

    if q_col is None or a_col is None:
        raise HTTPException(status_code=400, detail="Excel must have 'Question' and 'Answer' columns")

    # Import rows
    imported = 0
    skipped = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        question = str(row[q_col] or "").strip()
        answer = str(row[a_col] or "").strip()
        category = str(row[cat_col] or "").strip() if cat_col is not None else ""

        if not question or not answer:
            skipped += 1
            continue

        # Generate embedding and add FAQ
        embedding = embed_texts([question])[0]
        _faq_cache.add_admin_faq(
            question=question,
            answer=answer,
            school_id=school_id,
            embedding=embedding,
            category=category
        )
        imported += 1

    return {"status": "imported", "imported": imported, "skipped": skipped}


# ─── Email Alert Settings ─────────────────────────────────────────────────────

@router.get("/settings/email", dependencies=[Depends(require_admin)])
async def get_email_settings():
    """Get current email alert configuration."""
    config = get_email_config()
    # Mask password for security
    config["smtp_password"] = "••••••••" if config.get("smtp_password") else ""
    return config


class EmailSettingsRequest(BaseModel):
    enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    sender_email: str = ""
    recipient_emails: list[str] = []


@router.post("/settings/email", dependencies=[Depends(require_admin)])
async def update_email_settings(req: EmailSettingsRequest):
    """Update email alert settings (runtime only - restart reloads from config.yaml)."""
    update_email_config(req.model_dump())


# ─── Feedback Endpoints ───────────────────────────────────────────────────────

@router.get("/feedback/{school_id}", dependencies=[Depends(require_admin)])
async def get_feedback_list(school_id: str, rating: int = None, limit: int = 50, offset: int = 0):
    """Get parent feedback entries for a school. Filter by rating: 1=up, -1=down."""
    from app.main import _conn
    from app import db
    entries = db.get_feedback(_conn, school_id, rating=rating, limit=limit, offset=offset)
    stats = db.get_feedback_stats(_conn, school_id)
    return {
        "school_id": school_id,
        "entries": entries,
        "count": len(entries),
        "stats": stats,
    }


# ─── Enhanced Analytics ───────────────────────────────────────────────────────

@router.get("/analytics/{school_id}/trends", dependencies=[Depends(require_admin)])
async def get_query_trends(school_id: str, days: int = 30):
    """Get daily query counts for the last N days."""
    from app.main import _conn
    from datetime import datetime, timedelta
    since = (datetime.utcnow() - timedelta(days=days)).isoformat()
    rows = _conn.execute("""
        SELECT DATE(timestamp) as day, COUNT(*) as count
        FROM audit_log
        WHERE school_id = ? AND timestamp >= ?
        GROUP BY DATE(timestamp)
        ORDER BY day ASC
    """, (school_id, since)).fetchall()
    return {
        "school_id": school_id,
        "days": days,
        "trends": [{"date": r[0], "count": r[1]} for r in rows],
    }


@router.get("/analytics/{school_id}/peak-hours", dependencies=[Depends(require_admin)])
async def get_peak_hours(school_id: str, days: int = 30):
    """Get query counts grouped by hour of day (0-23)."""
    from app.main import _conn
    from datetime import datetime, timedelta
    since = (datetime.utcnow() - timedelta(days=days)).isoformat()
    rows = _conn.execute("""
        SELECT CAST(SUBSTR(timestamp, 12, 2) AS INTEGER) as hour, COUNT(*) as count
        FROM audit_log
        WHERE school_id = ? AND timestamp >= ?
        GROUP BY hour
        ORDER BY hour ASC
    """, (school_id, since)).fetchall()
    # Fill all 24 hours
    hour_map = {r[0]: r[1] for r in rows}
    hours = [{"hour": h, "count": hour_map.get(h, 0)} for h in range(24)]
    return {
        "school_id": school_id,
        "days": days,
        "hours": hours,
    }


@router.get("/analytics/{school_id}/satisfaction", dependencies=[Depends(require_admin)])
async def get_satisfaction(school_id: str):
    """Get satisfaction metrics from parent feedback."""
    from app.main import _conn
    from app import db
    stats = db.get_feedback_stats(_conn, school_id)
    return {
        "school_id": school_id,
        **stats,
    }
    return {"status": "updated", "enabled": req.enabled}
