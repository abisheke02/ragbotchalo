"""
Document ingestion pipeline:
  Parse file → Chunk text → Embed via llama.cpp → Store in LanceDB
  Also extracts metadata (applicable classes, category) from content.
"""
import hashlib
from pathlib import Path
import httpx
import lancedb
import pyarrow as pa
from app.config import EMBEDDING_URL, LLM_URL, CHUNK_SIZE, CHUNK_OVERLAP
from app.parsers import parse_file
from app.guardrails import check_text_for_injection
from app import db

# ─── LanceDB Setup ────────────────────────────────────────────

LANCEDB_PATH = Path(__file__).parent.parent / "data" / "lancedb"
LANCEDB_PATH.mkdir(parents=True, exist_ok=True)

_lance_db = lancedb.connect(str(LANCEDB_PATH))

# Schema for our vector table
SCHEMA = pa.schema([
    pa.field("id", pa.string()),
    pa.field("text", pa.string()),
    pa.field("source", pa.string()),
    pa.field("school_id", pa.string()),
    pa.field("category", pa.string()),
    pa.field("classes", pa.string()),          # JSON list: ["5", "6"] or ["all"]
    pa.field("page", pa.int32()),
    pa.field("chunk_index", pa.int32()),
    pa.field("vector", pa.list_(pa.float32(), 768)),  # EmbeddingGemma = 768 dims
    pa.field("source_type", pa.string()),      # "document" | "circular" | "homework"
    pa.field("student_ids", pa.string()),      # JSON list: ["STU123"] or ["all"] for class-wide content
    pa.field("branch", pa.string()),           # JSON list: ["Main Campus"] or ["all"] for every branch
])

# Columns added after the original schema. New tables get them via SCHEMA above;
# existing on-disk tables need a one-time backfill (see _ensure_schema).
_SCHEMA_MIGRATIONS = {
    "source_type": "'document'",
    "student_ids": "'[\"all\"]'",
    "branch": "'[\"all\"]'",
}


def _ensure_schema(table):
    """Backfill columns added after a table was first created. No-op if already present."""
    existing = set(table.schema.names)
    missing = {col: default for col, default in _SCHEMA_MIGRATIONS.items() if col not in existing}
    if missing:
        table.add_columns(missing)
    return table


def get_table(school_id: str):
    """Get or create LanceDB table for a school."""
    table_name = f"school_{school_id}"
    try:
        return _ensure_schema(_lance_db.open_table(table_name))
    except Exception:
        return _lance_db.create_table(table_name, schema=SCHEMA)


# ─── Chunking ─────────────────────────────────────────────────

def chunk_text(text: str) -> list[dict]:
    """Split text into chunks with overlap. Returns list of {text, page}."""
    chunks = []
    # Split by pages first (if page markers exist)
    pages = text.split("[Page ")
    
    for page_section in pages:
        page_num = 0
        content = page_section
        
        # Extract page number if present
        if "]" in page_section and page_section[0].isdigit():
            try:
                page_num = int(page_section.split("]")[0])
                content = page_section.split("]", 1)[1]
            except (ValueError, IndexError):
                pass
        
        # Chunk this page's content
        start = 0
        while start < len(content):
            end = start + CHUNK_SIZE
            chunk = content[start:end].strip()
            if chunk and len(chunk) > 20:  # Skip tiny fragments
                chunks.append({"text": chunk, "page": page_num})
            start = end - CHUNK_OVERLAP
    
    return chunks


# ─── Embedding ────────────────────────────────────────────────

def _l2_normalize(vec: list[float]) -> list[float]:
    """Normalize a vector to unit length. Distances/confidence scores are only
    meaningful when query and stored vectors are on the same scale — different
    embedding server implementations don't all normalize by default, so this is
    applied uniformly here regardless of which one is behind EMBEDDING_URL."""
    norm = sum(x * x for x in vec) ** 0.5
    return [x / norm for x in vec] if norm > 0 else vec


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Get L2-normalized embeddings from the embedding server."""
    # Batch in groups of 32 (llama.cpp batch limit)
    all_embeddings = []
    batch_size = 32

    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        response = httpx.post(
            EMBEDDING_URL,
            json={"input": batch},
            timeout=120.0
        )
        response.raise_for_status()
        data = response.json()

        # llama.cpp returns: [{"index":0, "embedding": [[...numbers...]]}]
        # Note: "embedding" is a nested list [[...]] not a flat list [...]
        if isinstance(data, list):
            embeddings = []
            for item in data:
                emb = item["embedding"]
                # Handle nested list [[...]] vs flat list [...]
                embeddings.append(emb[0] if isinstance(emb[0], list) else emb)
        elif "data" in data:
            embeddings = []
            for item in data["data"]:
                emb = item["embedding"]
                embeddings.append(emb[0] if isinstance(emb[0], list) else emb)
        else:
            emb = data.get("embedding", [])
            embeddings = [emb[0]] if emb and isinstance(emb[0], list) else [emb]

        all_embeddings.extend(embeddings)

    return [_l2_normalize(e) for e in all_embeddings]


# ─── Metadata Extraction ──────────────────────────────────────

def extract_metadata(text: str, filename: str) -> dict:
    """Use LLM to extract applicable classes and category from document content."""
    # Take first 800 chars for classification (fast, cheap)
    sample = text[:800]

    prompt = f"""Analyze this school document and extract metadata.
Document filename: {filename}
Document content (first 800 chars):
---
{sample}
---

Respond ONLY in this exact JSON format (no other text):
{{"classes": ["list of class numbers this applies to, or 'all' if general"], "category": "one of: circular, policy, fees, academic, general"}}

Examples:
- Fee circular for Class 5-8 → {{"classes": ["5","6","7","8"], "category": "fees"}}
- General holiday notice → {{"classes": ["all"], "category": "circular"}}
- Admission policy → {{"classes": ["all"], "category": "policy"}}"""

    try:
        response = httpx.post(
            LLM_URL,
            json={
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "max_tokens": 100
            },
            timeout=30.0
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]

        # Parse JSON from response
        import json
        # Find JSON in response (handle markdown code blocks)
        if "```" in content:
            content = content.split("```")[1].strip()
            if content.startswith("json"):
                content = content[4:].strip()
        
        metadata = json.loads(content)
        return {
            "classes": metadata.get("classes", ["all"]),
            "category": metadata.get("category", "general")
        }
    except Exception:
        # Fallback: if LLM fails, default to general/all
        return {"classes": ["all"], "category": "general"}


# ─── Main Ingestion Function ──────────────────────────────────

def compute_file_hash(file_bytes: bytes) -> str:
    """SHA256 hash of file content."""
    return hashlib.sha256(file_bytes).hexdigest()


def ingest_file(filepath: Path, school_id: str, conn: db.sqlite3.Connection, force: bool = False) -> int:
    """
    Full ingestion pipeline for a single file.
    Returns number of chunks created.
    """
    filename = str(filepath.name)
    file_bytes = filepath.read_bytes()
    file_hash = compute_file_hash(file_bytes)

    # Check if already ingested with same hash
    existing = db.get_document(conn, filename, school_id)
    if not force and existing and existing["file_hash"] == file_hash:
        return 0  # No change, skip

    # Parse document
    text = parse_file(filename, file_bytes)
    if not text or len(text.strip()) < 30:
        return 0  # Empty or too short

    # Flag (don't block) documents that contain prompt-injection-shaped text —
    # a real attempt could otherwise ride along in retrieved context straight
    # into the LLM's prompt. Still ingested normally; admins can review via
    # the existing ingestion-monitoring view.
    if check_text_for_injection(text):
        print(f"[Ingest] WARNING: '{filename}' contains text resembling a prompt-injection "
              f"attempt — ingesting anyway, but flagging for admin review.")

    # Extract metadata (classes, category)
    metadata = extract_metadata(text, filename)

    # Chunk
    chunks = chunk_text(text)
    if not chunks:
        return 0

    # Embed all chunks
    chunk_texts = [c["text"] for c in chunks]
    embeddings = embed_texts(chunk_texts)

    # Prepare records for LanceDB
    records = []
    for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
        records.append({
            "id": f"{school_id}_{filename}_chunk_{i}",
            "text": chunk["text"],
            "source": filename,
            "school_id": school_id,
            "category": metadata["category"],
            "classes": str(metadata["classes"]),  # Store as JSON string
            "page": chunk["page"],
            "chunk_index": i,
            "vector": embedding,
            "source_type": "document",
            "student_ids": '["all"]',
            "branch": '["all"]',
        })

    # Delete old chunks for this file (if replacing)
    table = get_table(school_id)
    try:
        table.delete(f"source = '{filename}'")
    except Exception:
        pass  # Table might be empty or file not found

    # Insert new chunks
    table.add(records)

    # Update SQLite metadata
    db.upsert_document(
        conn, filename, school_id, file_hash,
        chunk_count=len(records),
        category=metadata["category"],
        file_size=len(file_bytes),
        metadata=metadata
    )

    # Auto-generate FAQs from this document (runs in background-ish - synchronous but fast)
    try:
        from app.faq_generator import on_document_ingested
        on_document_ingested(text, filename, school_id, metadata, conn)
    except Exception as e:
        print(f"[Ingest] FAQ generation failed for {filename}: {e}")

    return len(records)


def delete_file_chunks(filename: str, school_id: str, conn: db.sqlite3.Connection):
    """Remove all chunks for a file from LanceDB and SQLite."""
    table = get_table(school_id)
    try:
        table.delete(f"source = '{filename}'")
    except Exception:
        pass
    db.delete_document(conn, filename, school_id)
