"""
Configuration loader - reads config.yaml and provides settings to all modules.
Auto-detects OS (Windows/Linux) and uses the correct paths.
"""
import yaml
import platform
from pathlib import Path

CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"


def load_config() -> dict:
    """Load configuration from config.yaml."""
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# Detect OS once
IS_WINDOWS = platform.system() == "Windows"
OS_KEY = "windows" if IS_WINDOWS else "linux"

# Load once at import time
_cfg = load_config()

# Server
HOST = _cfg["server"]["host"]
PORT = _cfg["server"]["port"]
API_KEY = _cfg["server"]["api_key"]
ADMIN_API_KEY = _cfg["server"].get("admin_api_key", API_KEY)

# Model endpoints
EMBEDDING_URL = _cfg["models"]["embedding_url"]
LLM_URL = _cfg["models"]["llm_url"]

# RAG settings
CHUNK_SIZE = _cfg["rag"]["chunk_size"]
CHUNK_OVERLAP = _cfg["rag"]["chunk_overlap"]
TOP_K = _cfg["rag"]["top_k"]
MAX_HISTORY = _cfg["rag"]["max_history"]
MIN_SIMILARITY = _cfg["rag"]["min_similarity"]
TEMPERATURE = _cfg["rag"]["temperature"]
MAX_TOKENS = _cfg["rag"]["max_tokens"]
SESSION_TTL_HOURS = _cfg["rag"].get("session_ttl_hours", 24)
MAX_INPUT_WORDS = _cfg["rag"].get("max_input_words", 100)
CURRENT_ACADEMIC_YEAR = _cfg["rag"].get("current_academic_year", "")

# Watcher
SCAN_INTERVAL = _cfg["watcher"]["scan_interval_seconds"]

# CORS
ALLOWED_ORIGINS = _cfg["cors"]["allowed_origins"]

# ERP Integration
_erp = _cfg.get("erp", {})
ERP_BASE_URL = _erp.get("base_url", "")
ERP_DOCUMENTS_ENDPOINT = _erp.get("documents_endpoint", "/api/student/{student_id}/documents")
ERP_CIRCULARS_ENDPOINT = _erp.get("circulars_endpoint", "/api/school/{school_id}/circulars")
ERP_HOMEWORK_ENDPOINT = _erp.get("homework_endpoint", "/api/school/{school_id}/homework")
ERP_SYNC_INTERVAL_MINUTES = _erp.get("sync_interval_minutes", 10)
ERP_TIMEOUT = _erp.get("timeout_seconds", 5)
ERP_CACHE_TTL_MINUTES = _erp.get("cache_ttl_minutes", 10)

# JWT
_jwt = _cfg.get("jwt", {})
JWT_SECRET = _jwt.get("secret", API_KEY)  # Fallback to API_KEY if not set
JWT_ALGORITHM = _jwt.get("algorithm", "HS256")


# Schools - resolve OS-specific paths
def _resolve_school_paths(schools: dict) -> dict:
    """Resolve docs_folder to the correct OS path based on detected platform."""
    resolved = {}
    for school_id, school_cfg in schools.items():
        resolved[school_id] = dict(school_cfg)
        docs = school_cfg.get("docs_folder", "")
        if isinstance(docs, dict):
            # Pick the path for current OS
            resolved[school_id]["docs_folder"] = docs.get(OS_KEY, docs.get("linux", ""))
        # If it's already a plain string, keep as-is (backward compatible)
    return resolved


SCHOOLS = _resolve_school_paths(_cfg["schools"])


def get_school_config(school_id: str) -> dict | None:
    """Get configuration for a specific school."""
    return SCHOOLS.get(school_id)


def get_school_docs_folder(school_id: str) -> str | None:
    """Get the docs folder path for a school (already OS-resolved)."""
    school = SCHOOLS.get(school_id)
    return school["docs_folder"] if school else None
