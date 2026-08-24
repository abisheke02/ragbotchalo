"""
RAG Query Pipeline:
  Embed query → Search LanceDB → Filter by role → Build prompt → Call LLM → Return answer
  
Supports both streaming and non-streaming responses.
"""
import json
import re
import httpx
from datetime import datetime
from app.config import LLM_URL, TOP_K, MAX_HISTORY, MIN_SIMILARITY, TEMPERATURE, MAX_TOKENS, SCHOOLS, CURRENT_ACADEMIC_YEAR
from app.ingest import embed_texts, get_table
from app.roles import filter_chunks_by_role, get_role_instruction
from app.guardrails import check_output
from app import db


def format_answer(text: str) -> str:
    """
    Post-process LLM output to ensure readable formatting.
    Handles cases where the model outputs inline bullets/dashes instead of newlines.
    """
    # ": - Item" → colon then newline bullet
    text = re.sub(r':\s*-\s+', r':\n- ', text)
    # "p.m. - " or "a.m. - " followed by anything = new bullet (next time slot)
    text = re.sub(r'([ap]\.m\.)\s*-\s+', r'\1\n- ', text)
    # " * Item" inline bullets
    text = re.sub(r' \* ', r'\n- ', text)
    # ". - Capital" = new item
    text = re.sub(r'\.\s+-\s+([A-Z])', r'.\n- \1', text)
    # Numbered items inline: "text 1. Item 2. Item"
    text = re.sub(r'([^\n\d])\s+(\d+)\.\s+', r'\1\n\2. ', text)
    return text.strip()


def build_system_prompt(school_id: str, role: str) -> str:
    """Construct system prompt with school name and role instructions."""
    school = SCHOOLS.get(school_id, {})
    school_name = school.get("name", "the school")
    fallback = school.get("fallback_message",
                          "I do not have an answer to this question. Please contact the school for further information.")

    role_instruction = get_role_instruction(role)

    return f"""You are a helpful assistant for {school_name}. Answer questions ONLY using the provided context documents.

Rules:
1. If the answer is NOT in the context, say: "{fallback}"
2. Never invent or assume information.
3. Be concise and clear.
4. Respond in the SAME LANGUAGE as the user's question.
5. If asked about specific student data (individual fees paid, marks, attendance), say: "For student-specific information, please use the parent portal or contact the school directly."
6. {role_instruction}
7. Format your response for readability:
   - Start with a one-line direct answer, then a blank line
   - Use **bold** for key terms
   - When listing items, put EACH item on its own line starting with "- " (dash space)
   - NEVER put multiple items on the same line
   - Example format for lists:
     - Item one
     - Item two
     - Item three
   - Do NOT cite sources or suggest follow-up questions
8. Dates in these documents follow Indian format (DD-MM-YYYY). For example, 07-04-2026 = 7th April 2026. Always display dates in written format like "7th April 2026".
9. Only answer using information relevant to the current academic year ({CURRENT_ACADEMIC_YEAR}). If asked about a different academic year, politely explain that you can only help with information for the current academic year.
10. Today's date is {datetime.now().strftime("%d-%m-%Y")} ({_ordinal_date(datetime.now())}). Documents may describe events as "tomorrow", "next week", or by a specific date — always check whether that date has already passed relative to today. If an event's date is in the past, say so (e.g. "That was on 7th April 2026, which has already passed") instead of presenting it as upcoming.
"""


def _ordinal_date(dt: datetime) -> str:
    """Format a date as '7th April 2026' for the system prompt."""
    day = dt.day
    suffix = "th" if 11 <= day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix} {dt.strftime('%B %Y')}"


def build_intro_message(school_id: str) -> str:
    """One-time Do's/Don'ts message shown at the start of a new chat session."""
    school = SCHOOLS.get(school_id, {})
    school_name = school.get("name", "the school")

    return (
        f"Welcome! I'm the {school_name} assistant. A few quick notes before we start:\n\n"
        f"I can help with:\n"
        f"- Homework, circulars, notices, holidays, and exams\n"
        f"- School policies and rules for the current academic year ({CURRENT_ACADEMIC_YEAR})\n\n"
        f"I can't help with:\n"
        f"- Information about other students, including siblings\n"
        f"- Information from previous or future academic years\n"
        f"- Topics unrelated to school"
    )


def retrieve(query: str, school_id: str, role: str, user_metadata: dict) -> tuple[list[dict], float]:
    """
    Embed query, search LanceDB, filter by role.
    Returns (chunks, top_similarity_score).
    """
    # Embed query
    query_embedding = embed_texts([query])[0]

    # Search LanceDB
    table = get_table(school_id)
    
    try:
        results = (
            table.search(query_embedding)
            .limit(TOP_K * 2)  # Fetch extra, then filter by role
            .to_list()
        )
    except Exception:
        return [], 0.0

    if not results:
        return [], 0.0

    # Filter by role
    filtered = filter_chunks_by_role(results, role, user_metadata)

    # Take top_k after filtering
    filtered = filtered[:TOP_K]

    # Get top similarity score
    # LanceDB returns _distance (L2 or cosine distance). Lower = more similar.
    # Convert to a 0-1 similarity: use 1/(1+distance) which always gives 0-1 range
    if filtered:
        distance = filtered[0].get("_distance", 999.0)
        top_score = 1.0 / (1.0 + distance)
    else:
        top_score = 0.0

    # Below the confidence floor — treat as "nothing found" rather than letting
    # the LLM guess from a weak match. Never guess is the standing rule here.
    if filtered and top_score < MIN_SIMILARITY:
        return [], top_score

    return filtered, top_score


def build_messages(query: str, chunks: list[dict], session_id: str,
                   school_id: str, role: str, conn) -> list[dict]:
    """Build the full message list for the LLM call.
    Limits context to avoid exceeding the model's SWA window (512 tokens).
    """
    # System prompt
    system_prompt = build_system_prompt(school_id, role)

    # Context from retrieved chunks — limit to top 3 and cap total context length
    # Gemma 4 E4B uses SWA=512 tokens, so keep prompt compact
    chunks = chunks[:3]
    context_parts = []
    for i, chunk in enumerate(chunks, 1):
        source = chunk.get("source", "unknown")
        text = chunk.get("text", "")
        context_parts.append(f"[{i}] (Source: {source})\n{text}")

    context_text = "\n---\n".join(context_parts)[:2000]  # Cap at ~500 tokens

    # Conversation history
    history = db.get_session_history(conn, session_id)
    recent_history = history[-4:]  # Last 2 turns only (keep prompt small for SWA)

    # Build messages
    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(recent_history)
    messages.append({
        "role": "user",
        "content": f"Context from school documents:\n---\n{context_text}\n---\n\nQuestion: {query}"
    })

    return messages


def _is_safe_to_cache(chunks: list[dict]) -> bool:
    """
    The FAQ cache replays answers to ANY parent asking a similar-enough question,
    with no per-user class/section/student scoping — so only ever cache an answer
    built entirely from content every parent, in every class, is allowed to see.
    Never cache anything that touched a restricted category, a specific class,
    or a specific student's private content.
    """
    for chunk in chunks[:3]:  # matches the cap used in build_messages
        if chunk.get("category", "general") in ("admin_only", "teacher_only"):
            return False
        try:
            classes = json.loads(chunk.get("classes", '["all"]'))
        except (json.JSONDecodeError, TypeError):
            classes = ["all"]
        if "all" not in classes:
            return False
        try:
            student_ids = json.loads(chunk.get("student_ids", '["all"]'))
        except (json.JSONDecodeError, TypeError):
            student_ids = ["all"]
        if "all" not in student_ids:
            return False
    return True


def chat(query: str, session_id: str, school_id: str,
         role: str, user_metadata: dict, conn) -> dict:
    """
    Full RAG pipeline (non-streaming).
    Returns dict with answer, sources, quote, confidence, follow_up.
    """
    # Retrieve relevant chunks
    chunks, top_score = retrieve(query, school_id, role, user_metadata)

    # If nothing found at all
    fallback = SCHOOLS.get(school_id, {}).get(
        "fallback_message",
        "I do not have an answer to this question. Please contact the school for further information."
    )

    # Only reject if NO chunks found at all. Let the LLM decide relevance.
    if not chunks:
        return {
            "answer": fallback,
            "sources": [],
            "quote": "",
            "confidence": top_score,
            "follow_up": [],
            "session_id": session_id,
            "cacheable": True,
        }

    # Build messages
    messages = build_messages(query, chunks, session_id, school_id, role, conn)

    # Call LLM
    response = httpx.post(
        LLM_URL,
        json={
            "messages": messages,
            "temperature": TEMPERATURE,
            "max_tokens": MAX_TOKENS,
            "stream": False
        },
        timeout=60.0
    )
    response.raise_for_status()
    resp_json = response.json()
    answer = resp_json["choices"][0]["message"]["content"]
    if not answer or not answer.strip():
        print(f"[RAG] WARNING: LLM returned empty answer. Usage: {resp_json.get('usage', {})}. Prompt tokens sent: {resp_json.get('usage', {}).get('prompt_tokens', '?')}")

    # Extract token usage from LLM response
    usage = resp_json.get("usage", {})
    prompt_tokens = usage.get("prompt_tokens", 0)
    completion_tokens = usage.get("completion_tokens", 0)

    # Output guardrail
    answer = check_output(answer)

    # Format for readability (split inline bullets onto new lines)
    answer = format_answer(answer)

    # Extract follow-up questions (if LLM generated them with "• ")
    follow_up = []
    lines = answer.split("\n")
    main_answer_lines = []
    for line in lines:
        if line.strip().startswith("• ") and "?" in line:
            follow_up.append(line.strip().lstrip("• ").strip())
        else:
            main_answer_lines.append(line)

    clean_answer = "\n".join(main_answer_lines).strip()

    # If somehow the main answer is empty, use the full answer
    if not clean_answer:
        clean_answer = answer.strip()

    # Sources
    sources = list(set(chunk.get("source", "") for chunk in chunks if chunk.get("source")))

    # Best quote (top chunk text)
    quote = chunks[0].get("text", "")[:200] if chunks else ""

    # Save to session history
    history = db.get_session_history(conn, session_id)
    history.append({"role": "user", "content": query})
    history.append({"role": "assistant", "content": clean_answer})
    # Trim to max history
    if len(history) > MAX_HISTORY * 2:
        history = history[-(MAX_HISTORY * 2):]
    db.save_session_history(conn, session_id, history, role)

    # Audit log
    db.log_query(conn, session_id, school_id, role, query, clean_answer, sources, top_score,
                 prompt_tokens=prompt_tokens, completion_tokens=completion_tokens)

    return {
        "answer": clean_answer,
        "sources": sources,
        "quote": quote,
        "confidence": top_score,
        "follow_up": follow_up[:3],
        "session_id": session_id,
        "cacheable": _is_safe_to_cache(chunks),
    }


def chat_stream(query: str, session_id: str, school_id: str,
                role: str, user_metadata: dict, conn):
    """
    Streaming RAG pipeline. Yields token strings as they arrive.
    At the end, yields a JSON dict with metadata (sources, confidence, follow_up).
    """
    # Retrieve
    chunks, top_score = retrieve(query, school_id, role, user_metadata)

    fallback = SCHOOLS.get(school_id, {}).get(
        "fallback_message",
        "I do not have an answer to this question. Please contact the school for further information."
    )

    # Only reject if NO chunks found at all
    if not chunks:
        yield {"type": "token", "data": fallback}
        yield {"type": "done", "data": {"sources": [], "confidence": top_score, "follow_up": []}}
        return

    # Build messages
    messages = build_messages(query, chunks, session_id, school_id, role, conn)

    # Stream from LLM
    full_answer = ""
    with httpx.stream(
        "POST", LLM_URL,
        json={
            "messages": messages,
            "temperature": TEMPERATURE,
            "max_tokens": MAX_TOKENS,
            "stream": True
        },
        timeout=60.0
    ) as response:
        for line in response.iter_lines():
            if not line or not line.startswith("data: "):
                continue
            data_str = line[6:]  # Remove "data: " prefix
            if data_str.strip() == "[DONE]":
                break
            try:
                data = json.loads(data_str)
                token = data.get("choices", [{}])[0].get("delta", {}).get("content", "")
                if token:
                    full_answer += token
                    yield {"type": "token", "data": token}
            except (json.JSONDecodeError, IndexError, KeyError):
                continue

    # Post-process
    sources = list(set(chunk.get("source", "") for chunk in chunks if chunk.get("source")))

    # Extract follow-ups from answer
    follow_up = []
    for line in full_answer.split("\n"):
        if line.strip().startswith("• ") and "?" in line:
            follow_up.append(line.strip().lstrip("• ").strip())

    # Save to session
    history = db.get_session_history(conn, session_id)
    history.append({"role": "user", "content": query})
    history.append({"role": "assistant", "content": full_answer})
    if len(history) > MAX_HISTORY * 2:
        history = history[-(MAX_HISTORY * 2):]
    db.save_session_history(conn, session_id, history, role)

    # Audit
    db.log_query(conn, session_id, school_id, role, query, full_answer, sources, top_score)

    # Final metadata event
    yield {"type": "done", "data": {"sources": sources, "confidence": top_score, "follow_up": follow_up[:3]}}
