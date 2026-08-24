"""
FastAPI application - main entry point.
Routes: /chat, /chat/stream, /documents, /rescan, /health, /config/school
"""
import asyncio
import concurrent.futures
import json
import httpx
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse
from pathlib import Path

from app.config import HOST, PORT, API_KEY, ALLOWED_ORIGINS, SCHOOLS, EMBEDDING_URL, LLM_URL, SESSION_TTL_HOURS
from app.models import ChatRequest, ChatResponse, HealthResponse, SchoolConfig
from app.query import chat, chat_stream, build_intro_message
from app.guardrails import check_input, validate_school_id, check_repeat_question, check_greeting
from app.auth import get_current_user, TokenClaims
from app.security import SecurityHeadersMiddleware, check_rate_limit
from app.faq_cache import FAQCache
from app.ingest import embed_texts
from app.suggestions import get_suggestions
from app.faq_generator import get_faqs_for_parent, ensure_auto_faq_table, generate_faqs_from_text, store_auto_faqs, delete_faqs_for_file
from app.email_alerts import send_unanswered_alert
from app.watcher import full_scan
from app.admin import router as admin_router
from app import db

# ─── App Setup ────────────────────────────────────────────────

app = FastAPI(
    title="Chalo Schools RAG Chatbot",
    version="1.0.0",
    description="AI-powered school document chatbot with multi-tenant support"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Security headers
app.add_middleware(SecurityHeadersMiddleware)

# Static files (logos, etc.)
static_path = Path(__file__).parent.parent / "static"
static_path.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")

# Admin API router
app.include_router(admin_router)

# Database connection
_conn = db.get_db()

# FAQ Cache
_faq_cache = FAQCache(_conn)


# ─── Auth Dependency ──────────────────────────────────────────

def verify_auth(request: Request) -> TokenClaims | None:
    """
    Validate authentication. Supports:
    1. Bearer JWT token (production - from Chalo ERP)
    2. X-API-Key (dev/testing fallback)
    Returns TokenClaims if JWT, None if dev mode (API key).
    """
    claims = get_current_user(request)
    if claims is None:
        # Dev mode (API key auth) - no claims available
        return None
    return claims


# ─── Routes ───────────────────────────────────────────────────

@app.get("/health", response_model=HealthResponse)
async def health():
    """Health check - verifies all services are running."""
    # Check embedding server
    embed_status = "disconnected"
    try:
        r = httpx.post(EMBEDDING_URL, json={"input": "test"}, timeout=5.0)
        if r.status_code == 200:
            embed_status = "connected"
    except Exception:
        pass

    # Check LLM server
    llm_status = "disconnected"
    try:
        r = httpx.post(LLM_URL, json={
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 5
        }, timeout=5.0)
        if r.status_code == 200:
            llm_status = "connected"
    except Exception:
        pass

    return HealthResponse(
        status="ok" if embed_status == "connected" and llm_status == "connected" else "degraded",
        embedding_server=embed_status,
        llm_server=llm_status,
        lancedb="ok",
        schools_configured=len(SCHOOLS),
        total_documents=db.get_document_count(_conn),
        total_chunks=db.get_total_chunks(_conn)
    )


@app.post("/chat", response_model=ChatResponse,
          dependencies=[Depends(verify_auth), Depends(check_rate_limit)])
async def chat_endpoint(req: ChatRequest, request: Request):
    """Main chat endpoint (non-streaming)."""
    claims = verify_auth(request)
    # Validate input
    error = check_input(req.message)
    if error:
        return ChatResponse(answer=error, session_id=req.session_id)

    # Casual small talk (hi, ok, thanks, bye) — skip search/AI entirely
    greeting_answer = check_greeting(req.message)
    if greeting_answer:
        return ChatResponse(answer=greeting_answer, session_id=req.session_id)

    if not validate_school_id(req.school_id, SCHOOLS):
        raise HTTPException(status_code=400, detail=f"Unknown school_id: {req.school_id}")

    # Determine school_id and metadata from JWT claims or request
    school_id = claims.school_id if claims else req.school_id
    metadata = req.metadata
    if claims:
        metadata = {
            "class": claims.student_class,
            "section": claims.section,
            "branch": claims.branch,
            "student_name": claims.student_name,
            "student_id": claims.student_id,
        }

    # Check for a repeat of an earlier question in this session
    history = db.get_session_history(_conn, req.session_id)
    is_first_message = len(history) == 0
    repeat_answer = check_repeat_question(history, req.message)
    if repeat_answer:
        return ChatResponse(answer=repeat_answer, session_id=req.session_id)

    intro = build_intro_message(school_id) if is_first_message else ""

    # Check FAQ cache first — scoped to this parent's class so an answer
    # cached for a different class is never replayed here
    class_context = str(metadata.get("class", "") or "")
    query_embedding = embed_texts([req.message])[0]
    cached_answer = _faq_cache.lookup(query_embedding, school_id, class_context)
    if cached_answer:
        return ChatResponse(answer=cached_answer, session_id=req.session_id, intro=intro)

    # Check auto-generated FAQs (exact match on question text)
    try:
        from app.faq_generator import ensure_auto_faq_table
        ensure_auto_faq_table(_conn)
        row = _conn.execute(
            "SELECT answer FROM auto_faqs WHERE school_id = ? AND question = ? AND is_active = 1",
            (school_id, req.message)
        ).fetchone()
        if row and row[0]:
            return ChatResponse(answer=row[0], session_id=req.session_id, intro=intro)
    except Exception:
        pass

    # Run RAG pipeline
    result = chat(
        query=req.message,
        session_id=req.session_id,
        school_id=school_id,
        role="parent",
        user_metadata=metadata,
        conn=_conn
    )

    # Record in FAQ cache (for auto-caching frequent questions) — but never cache
    # an answer built from restricted or student-specific content, since the
    # cache has no per-user scoping and would replay it to any parent.
    if result.get("cacheable", False):
        _faq_cache.record_question(req.message, result["answer"], query_embedding, school_id, class_context)

    # Check if this was a fallback answer (unanswered)
    fallback_msg = SCHOOLS.get(school_id, {}).get("fallback_message", "I do not have an answer")
    if fallback_msg and result["answer"].startswith(fallback_msg[:30]):
        # Generate suggestions for poorly phrased but relevant questions
        suggestions = get_suggestions(req.message, school_id, role="parent", user_metadata=metadata)
        if suggestions:
            result["suggestions"] = suggestions

        # Send email alert for unanswered question
        send_unanswered_alert(req.message, school_id, req.session_id)

    return ChatResponse(**result, intro=intro)


@app.post("/chat/stream",
          dependencies=[Depends(verify_auth), Depends(check_rate_limit)])
async def chat_stream_endpoint(req: ChatRequest, request: Request):
    """Streaming chat endpoint (Server-Sent Events)."""
    claims = verify_auth(request)
    # Validate input
    error = check_input(req.message)
    if error:
        async def error_gen():
            yield {"event": "token", "data": error}
            yield {"event": "done", "data": json.dumps({"sources": [], "confidence": 0, "follow_up": []})}
        return EventSourceResponse(error_gen())

    # Casual small talk (hi, ok, thanks, bye) — skip search/AI entirely
    greeting_answer = check_greeting(req.message)
    if greeting_answer:
        async def greeting_gen():
            yield {"event": "token", "data": greeting_answer}
            yield {"event": "done", "data": json.dumps({"sources": [], "confidence": 0, "follow_up": []})}
        return EventSourceResponse(greeting_gen())

    if not validate_school_id(req.school_id, SCHOOLS):
        raise HTTPException(status_code=400, detail=f"Unknown school_id: {req.school_id}")

    # Determine school_id and metadata from JWT claims or request
    school_id = claims.school_id if claims else req.school_id
    metadata = req.metadata
    if claims:
        metadata = {
            "class": claims.student_class,
            "section": claims.section,
            "branch": claims.branch,
            "student_name": claims.student_name,
            "student_id": claims.student_id,
        }

    # Check for a repeat of an earlier question in this session
    history = db.get_session_history(_conn, req.session_id)
    is_first_message = len(history) == 0
    repeat_answer = check_repeat_question(history, req.message)
    if repeat_answer:
        async def repeat_gen():
            yield {"event": "token", "data": repeat_answer}
            yield {"event": "done", "data": json.dumps({"sources": [], "confidence": 1.0, "follow_up": []})}
        return EventSourceResponse(repeat_gen())

    intro = build_intro_message(school_id) if is_first_message else ""

    # Check FAQ cache first — scoped to this parent's class
    class_context = str(metadata.get("class", "") or "")
    query_embedding = embed_texts([req.message])[0]
    cached_answer = _faq_cache.lookup(query_embedding, school_id, class_context)
    if cached_answer:
        async def cached_gen():
            if intro:
                yield {"event": "intro", "data": intro}
            yield {"event": "token", "data": cached_answer}
            yield {"event": "done", "data": json.dumps({"sources": [], "confidence": 1.0, "follow_up": [], "cached": True})}
        return EventSourceResponse(cached_gen())

    async def generate():
        if intro:
            yield {"event": "intro", "data": intro}
        for event in chat_stream(
            query=req.message,
            session_id=req.session_id,
            school_id=school_id,
            role="parent",
            user_metadata=metadata,
            conn=_conn
        ):
            if event["type"] == "token":
                yield {"event": "token", "data": event["data"]}
            elif event["type"] == "done":
                yield {"event": "done", "data": json.dumps(event["data"])}
            await asyncio.sleep(0)  # Yield control

    return EventSourceResponse(generate())


@app.get("/chat/session-info", dependencies=[Depends(verify_auth)])
async def session_info(session_id: str):
    """Check if a session exists and has history. Helps frontend show session expiry notice."""
    history = db.get_session_history(_conn, session_id)
    has_history = len(history) > 0
    return {
        "session_id": session_id,
        "has_history": has_history,
        "message_count": len(history),
        "session_ttl_hours": SESSION_TTL_HOURS,
        "notice": (
            f"Your chat history is kept for {SESSION_TTL_HOURS} hours. After that, a new conversation starts."
            if SESSION_TTL_HOURS > 0 else "Your chat history is kept permanently."
        )
    }


@app.get("/chat/suggested-questions", dependencies=[Depends(verify_auth)])
async def get_suggested_questions(request: Request, school_id: str = "",
                                   student_class: str = "", limit: int = 5):
    """
    Get auto-generated FAQ questions relevant to a parent.
    Filtered by school + class. Used by chat UI for quick-action buttons.
    """
    claims = verify_auth(request)

    # Get school_id and class from JWT if available
    if claims:
        school_id = claims.school_id
        student_class = claims.student_class or student_class

    if not school_id:
        return {"questions": [], "count": 0}

    ensure_auto_faq_table(_conn)
    faqs = get_faqs_for_parent(_conn, school_id, student_class, limit=limit)

    return {
        "school_id": school_id,
        "student_class": student_class,
        "questions": faqs,
        "count": len(faqs),
    }


@app.post("/chat/feedback", dependencies=[Depends(verify_auth)])
async def submit_feedback(request: Request):
    """Submit thumbs up/down feedback on a chatbot answer."""
    body = await request.json()
    claims = verify_auth(request)

    school_id = body.get("school_id", "")
    session_id = body.get("session_id", "")
    question = body.get("question", "")
    answer = body.get("answer", "")
    rating = body.get("rating", 0)
    comment = body.get("comment", "")

    # Validate rating
    if rating not in (1, -1):
        raise HTTPException(status_code=400, detail="rating must be 1 (up) or -1 (down)")

    if not question:
        raise HTTPException(status_code=400, detail="question is required")

    # Use JWT school_id if available
    if claims:
        school_id = claims.school_id

    if not school_id:
        raise HTTPException(status_code=400, detail="school_id is required")

    feedback_id = db.save_feedback(_conn, school_id, session_id, question, answer, rating, comment)
    return {"id": feedback_id, "status": "saved"}


@app.get("/documents/{school_id}", dependencies=[Depends(verify_auth)])
async def list_documents(school_id: str):
    """List all ingested documents for a school (admin only)."""
    if not validate_school_id(school_id, SCHOOLS):
        raise HTTPException(status_code=400, detail=f"Unknown school_id: {school_id}")
    docs = db.list_documents(_conn, school_id)
    return {"school_id": school_id, "documents": docs, "count": len(docs)}


@app.post("/rescan/{school_id}", dependencies=[Depends(verify_auth)])
async def rescan_school(school_id: str):
    """Trigger immediate folder rescan for a school (admin only). Runs in background."""
    if not validate_school_id(school_id, SCHOOLS):
        raise HTTPException(status_code=400, detail=f"Unknown school_id: {school_id}")
    school_cfg = SCHOOLS[school_id]

    # Run in background thread so it doesn't block the server
    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, _rescan_and_generate, school_id, school_cfg["docs_folder"])

    return {"status": "started", "school_id": school_id, "message": "Rescan started in background. FAQs will be generated automatically."}


@app.post("/sync-erp/{school_id}", dependencies=[Depends(verify_auth)])
async def sync_erp_school(school_id: str):
    """Trigger immediate ERP circular/homework sync for a school (admin only). Runs in background."""
    if not validate_school_id(school_id, SCHOOLS):
        raise HTTPException(status_code=400, detail=f"Unknown school_id: {school_id}")

    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, _sync_erp, school_id)

    return {"status": "started", "school_id": school_id, "message": "ERP sync started in background."}


def _sync_erp(school_id: str):
    """Background: pull circulars + homework from ERP and index them (runs in thread pool)."""
    from app.erp_sync import sync_circulars, sync_homework
    try:
        n_circ = sync_circulars(school_id)
        n_hw = sync_homework(school_id)
        print(f"[ERP Sync] Completed for {school_id}: {n_circ} circulars, {n_hw} homework indexed")
    except Exception as e:
        print(f"[ERP Sync] ERROR for {school_id}: {e}")


def _rescan_and_generate(school_id: str, docs_folder: str):
    """Background: rescan + generate FAQs (runs in thread pool)."""
    try:
        full_scan(school_id, docs_folder, force=True)
        faq_count = _generate_faqs_for_school(school_id)
        print(f"[Rescan] Completed for {school_id}: {faq_count} FAQs generated")
    except Exception as e:
        print(f"[Rescan] ERROR for {school_id}: {e}")


@app.post("/generate-faqs/{school_id}", dependencies=[Depends(verify_auth)])
async def generate_faqs_endpoint(school_id: str):
    """Generate auto-FAQs for all ingested documents in a school. Does NOT re-ingest."""
    if not validate_school_id(school_id, SCHOOLS):
        raise HTTPException(status_code=400, detail=f"Unknown school_id: {school_id}")

    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, _generate_faqs_for_school, school_id)

    return {"status": "started", "school_id": school_id, "message": "FAQ generation started in background."}


def _generate_faqs_for_school(school_id: str) -> int:
    """Generate FAQs for all already-ingested documents of a school."""
    from app.parsers import parse_file
    from pathlib import Path
    import json

    docs = db.list_documents(_conn, school_id)
    print(f"[FAQ Gen] Found {len(docs)} documents for {school_id}")
    total_faqs = 0
    school_cfg = SCHOOLS[school_id]
    docs_folder = Path(school_cfg["docs_folder"])

    for doc in docs:
        # Find the file - could be in subfolders
        filepath = docs_folder / doc["filename"]
        if not filepath.exists():
            # Search recursively in subfolders
            matches = list(docs_folder.rglob(doc["filename"]))
            if matches:
                filepath = matches[0]
            else:
                print(f"[FAQ Gen] SKIP - file not found: {filepath}")
                continue
        text = parse_file(doc["filename"], filepath.read_bytes())
        if not text or len(text.strip()) < 50:
            print(f"[FAQ Gen] SKIP - no text extracted: {doc['filename']} (len={len(text.strip()) if text else 0})")
            continue
        try:
            metadata_str = doc["metadata_json"] if doc["metadata_json"] else "{}"
            metadata = json.loads(metadata_str) if metadata_str != "{}" else {"classes": ["all"], "category": "general"}
        except (json.JSONDecodeError, KeyError, TypeError):
            metadata = {"classes": ["all"], "category": "general"}
        print(f"[FAQ Gen] Generating FAQs for: {doc['filename']} (text length: {len(text)})")
        try:
            faqs = generate_faqs_from_text(text, doc["filename"], school_id, metadata)
            print(f"[FAQ Gen] Got {len(faqs)} FAQs from {doc['filename']}")
            stored = store_auto_faqs(_conn, faqs)
            total_faqs += stored
        except Exception as e:
            print(f"[FAQ Gen] ERROR generating for {doc['filename']}: {e}")

    print(f"[FAQ Gen] Total FAQs generated for {school_id}: {total_faqs}")
    return total_faqs



@app.post("/debug/query", dependencies=[Depends(verify_auth)])
async def debug_query(req: ChatRequest):
    """
    Debug endpoint: shows what the RAG pipeline retrieves for a query.
    Returns raw chunks (before and after role filtering), similarity scores, and metadata.
    Use this to diagnose "can't answer" issues.
    """
    from app.ingest import embed_texts, get_table
    from app.roles import filter_chunks_by_role
    from app.config import TOP_K

    school_id = req.school_id
    query = req.message
    metadata = req.metadata

    # Step 1: Embed query
    query_embedding = embed_texts([query])[0]

    # Step 2: Search LanceDB (raw results, no filtering)
    table = get_table(school_id)
    try:
        raw_results = table.search(query_embedding).limit(TOP_K * 3).to_list()
    except Exception as e:
        return {"error": f"LanceDB search failed: {e}", "chunks_in_table": 0}

    # Step 3: Show raw results before filtering
    raw_chunks = [{
        "text": r.get("text", "")[:200],
        "source": r.get("source", ""),
        "classes": r.get("classes", ""),
        "category": r.get("category", ""),
        "distance": r.get("_distance", 999),
        "similarity": round(1.0 / (1.0 + r.get("_distance", 999)), 4),
    } for r in raw_results[:10]]

    # Step 4: Apply role filtering
    filtered = filter_chunks_by_role(raw_results, "parent", metadata)

    filtered_chunks = [{
        "text": r.get("text", "")[:200],
        "source": r.get("source", ""),
        "classes": r.get("classes", ""),
        "distance": r.get("_distance", 999),
    } for r in filtered[:TOP_K]]

    return {
        "query": query,
        "school_id": school_id,
        "user_metadata": metadata,
        "raw_results_count": len(raw_results),
        "after_role_filter_count": len(filtered),
        "raw_top_10": raw_chunks,
        "filtered_top_k": filtered_chunks,
        "diagnosis": (
            "NO CHUNKS IN TABLE" if len(raw_results) == 0
            else "ROLE FILTER REMOVED ALL CHUNKS" if len(raw_results) > 0 and len(filtered) == 0
            else f"OK - {len(filtered)} chunks passed to LLM. If still no answer, LLM couldn't find info in these chunks."
        )
    }


@app.get("/config/school/{school_id}", dependencies=[Depends(verify_auth)])
async def get_school_config(school_id: str):
    """Get school branding config for the chat widget."""
    if not validate_school_id(school_id, SCHOOLS):
        raise HTTPException(status_code=400, detail=f"Unknown school_id: {school_id}")

    school = SCHOOLS[school_id]
    recent_docs = db.get_recent_documents(_conn, school_id, limit=3)

    return SchoolConfig(
        school_name=school["name"],
        primary_color=school.get("primary_color", "#1a5276"),
        welcome_message=f"Hello! I'm the {school['name']} assistant. I can help with school policies, circulars, fees, and more.",
        recent_documents=recent_docs
    )


# ─── Run ──────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=HOST, port=PORT)
