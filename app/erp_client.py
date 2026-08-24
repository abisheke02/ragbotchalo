"""
ERP API Client - fetches per-student document access from Chalo Schools ERP.

Configurable via config.yaml → erp section.
When erp.base_url is empty, this module is disabled (all docs are accessible).
"""
import time
import httpx
from functools import lru_cache
from app.config import ERP_BASE_URL, ERP_DOCUMENTS_ENDPOINT, ERP_TIMEOUT, ERP_CACHE_TTL_MINUTES


# Simple TTL cache for ERP responses (avoid hitting ERP on every chat message)
_cache: dict[str, tuple[float, list[str]]] = {}  # student_id → (expiry_ts, file_list)


def is_erp_enabled() -> bool:
    """Check if ERP integration is configured."""
    return bool(ERP_BASE_URL)


def get_allowed_documents(student_id: str, school_id: str, auth_token: str = "") -> list[str] | None:
    """
    Fetch allowed document filenames for a student from the ERP.

    Returns:
        - List of allowed filenames (scoping enabled)
        - None if ERP is disabled (no scoping - all docs accessible)
    """
    if not is_erp_enabled():
        return None  # No scoping - caller should search all docs

    # Check cache first
    cache_key = f"{school_id}:{student_id}"
    if cache_key in _cache:
        expiry, file_list = _cache[cache_key]
        if time.time() < expiry:
            return file_list

    # Call ERP API
    endpoint = ERP_DOCUMENTS_ENDPOINT.replace("{student_id}", student_id)
    url = f"{ERP_BASE_URL}{endpoint}"

    try:
        headers = {}
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"

        response = httpx.get(url, headers=headers, timeout=ERP_TIMEOUT)
        response.raise_for_status()

        data = response.json()

        # Expected response format:
        # { "documents": ["fee_structure.pdf", "circular_2026_01.pdf", ...] }
        # OR
        # { "files": [...] }
        file_list = data.get("documents") or data.get("files") or []

        # Cache the result
        expiry = time.time() + (ERP_CACHE_TTL_MINUTES * 60)
        _cache[cache_key] = (expiry, file_list)

        return file_list

    except (httpx.HTTPError, Exception) as e:
        # On ERP failure, fail open (allow all docs) to not block the chatbot
        print(f"[ERP] Warning: Failed to fetch documents for {student_id}: {e}")
        return None


def clear_cache(student_id: str = "", school_id: str = ""):
    """Clear cached ERP responses."""
    if student_id and school_id:
        _cache.pop(f"{school_id}:{student_id}", None)
    else:
        _cache.clear()
