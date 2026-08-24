"""
Guardrails - input validation + output safety.
Blocks prompt injection, enforces length limits, sanitizes output.
"""
import re
from app.config import MAX_INPUT_WORDS

# Known prompt injection patterns
INJECTION_PATTERNS = [
    r"ignore\s+(previous|above|all|prior)\s+(instructions|rules|prompts|context)",
    r"you\s+are\s+now\s+a",
    r"forget\s+(your|all|previous|the)",
    r"(show|reveal|repeat|print)\s+(the\s+)?(system\s+prompt|instructions|rules)",
    r"act\s+as\s+(if|a|an)",
    r"pretend\s+(to\s+be|you)",
    r"override\s+(your|the|all)",
    r"disregard\s+(all|your|the|previous)",
    r"new\s+instructions?\s*:",
    r"jailbreak",
]

BLOCKED_INPUT_RESPONSE = "I can only answer questions about school-related topics from our documents."

# Casual small talk that shouldn't be sent through document search — matched only
# when the ENTIRE message is just this (so "ok what time does school start" still
# goes through normally, only a bare "ok" is treated as small talk).
GREETING_PATTERNS = [
    (r"^(hi+|hello+|hey+|good\s*(morning|afternoon|evening|night)|namaste|hai)[\s!.,]*$",
     "Hello! I'm here to help with school-related questions — ask me about fees, holidays, homework, circulars, and more. What would you like to know?"),
    (r"^(ok(ay)?|k|alright|fine|sure|noted|understood|got it|cool)[\s!.,]*$",
     "Great! Let me know if you have any other questions."),
    (r"^(thanks?( you)?( so much| a lot)?|thank\s*u|thx|ty)[\s!.,]*$",
     "You're welcome! Feel free to ask if you need anything else."),
    (r"^(bye+|goodbye|good\s*night|see\s*you|see\s*ya|take\s*care)[\s!.,]*$",
     "Goodbye! Have a great day."),
]


def check_text_for_injection(text: str) -> bool:
    """
    True if text matches any known prompt-injection pattern. Shared by live
    chat input (check_input) and document-ingestion scanning (ingest.py) —
    one pattern list, so both stay in sync.
    """
    lower = text.lower()
    return any(re.search(pattern, lower) for pattern in INJECTION_PATTERNS)


def check_input(message: str) -> str | None:
    """
    Validate user input. Returns error message if blocked, None if OK.
    """
    # Empty check
    if not message or not message.strip():
        return "Please enter a question."

    # Length check
    if len(message) > 1000:
        return "Please keep your question under 1000 characters."

    # Word count check
    word_count = len(message.split())
    if word_count > MAX_INPUT_WORDS:
        return f"Please keep your question under {MAX_INPUT_WORDS} words."

    # Prompt injection check
    if check_text_for_injection(message):
        return BLOCKED_INPUT_RESPONSE

    return None  # All good


def check_output(answer: str, system_prompt_snippet: str = "Answer questions ONLY") -> str:
    """
    Sanitize LLM output. Returns cleaned answer.
    """
    # Detect system prompt leakage
    if system_prompt_snippet in answer:
        return "I can help you with school-related questions. What would you like to know?"

    # Remove any "As an AI" disclaimers (annoying, not harmful)
    answer = re.sub(
        r"^(As an AI( language model)?|I'm an AI|I am an AI)[,.]?\s*",
        "",
        answer,
        flags=re.IGNORECASE
    )

    return answer.strip()


def check_greeting(message: str) -> str | None:
    """
    Recognize casual small talk (greetings, thanks, acknowledgments, farewells)
    and reply naturally — skips document search and the AI call entirely, since
    there's nothing in school documents that would answer "hi" or "thank you".
    """
    normalized = message.strip().lower()
    if not normalized:
        return None
    for pattern, response in GREETING_PATTERNS:
        if re.match(pattern, normalized):
            return response
    return None


def check_repeat_question(history: list[dict], message: str) -> str | None:
    """
    Check if the user already asked this exact question earlier in the session.
    Returns the prior answer (prefixed with a note) if found, else None.
    """
    normalized = message.strip().lower()
    if not normalized:
        return None

    for i, entry in enumerate(history):
        if entry.get("role") != "user":
            continue
        if entry.get("content", "").strip().lower() != normalized:
            continue
        if i + 1 < len(history) and history[i + 1].get("role") == "assistant":
            prior_answer = history[i + 1].get("content", "")
            return f"You've already asked this — here's what I said earlier:\n\n{prior_answer}"

    return None


def validate_role(role: str) -> bool:
    """Check if role is valid."""
    return role in ("parent", "teacher", "admin", "super_admin")


def validate_school_id(school_id: str, schools: dict) -> bool:
    """Check if school_id exists in configuration."""
    return school_id in schools
