# Chalo Schools RAG Chatbot Service

AI-powered document chatbot for school ERP. Multi-tenant, role-based, fully local.

## Quick Start (Windows — for testing)

### Prerequisites

1. **Python 3.11+** — [Download](https://www.python.org/downloads/)
2. **llama.cpp** — [Download Windows build](https://github.com/ggerganov/llama.cpp/releases)
   - Download the latest `llama-*-win-x64.zip`
   - Extract `llama-server.exe` and put it in your PATH (or in this folder)
3. **Tesseract OCR** — [Download Windows installer](https://github.com/UB-Mannheim/tesseract/wiki)
   - Install with Hindi, Tamil, Telugu, Marathi language packs
   - Add to PATH: `C:\Program Files\Tesseract-OCR`

### Step 1: Download Models

Download these two GGUF files and place in the `models/` folder:

| Model | Download Link | Size |
|-------|--------------|------|
| EmbeddingGemma 300M | [HuggingFace](https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF) | ~600 MB |
| Gemma 4 E2B Q4_K_M | [HuggingFace](https://huggingface.co/bartowski/google_gemma-4-E2B-it-GGUF) | ~1.5 GB |

Rename them to:
```
models/embeddinggemma-300m.gguf
models/gemma-4-E2B-it-Q4_K_M.gguf
```

### Step 2: Install Python Packages

```bash
cd rag-service
pip install -r requirements.txt
```

### Step 3: Configure

Edit `config.yaml`:
- Set your `api_key`
- Set `docs_folder` paths for each school
- Adjust any settings as needed

### Step 4: Create Document Folders

```bash
mkdir -p /data/schools/SCH001/docs/policies
mkdir -p /data/schools/SCH001/docs/circulars
mkdir -p /data/schools/SCH002/docs/policies
mkdir -p /data/schools/SCH002/docs/circulars
mkdir -p /data/schools/SCH003/docs/policies
mkdir -p /data/schools/SCH003/docs/circulars
```

Or on Windows:
```cmd
mkdir data\schools\SCH001\docs\policies
mkdir data\schools\SCH001\docs\circulars
mkdir data\schools\SCH002\docs\policies
mkdir data\schools\SCH002\docs\circulars
mkdir data\schools\SCH003\docs\policies
mkdir data\schools\SCH003\docs\circulars
```

### Step 5: Drop Some Test Documents

Put a few PDFs/DOCXs into any school's docs folder. They'll be auto-ingested.

### Step 6: Run

**Windows:**
```cmd
start.bat
```

**Linux/WSL:**
```bash
chmod +x start.sh
./start.sh
```

### Step 7: Test

Open browser: http://localhost:8000/docs (Swagger UI)

Or test with curl:
```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: change-me-to-a-secure-key" \
  -d '{
    "message": "What are the school policies?",
    "school_id": "SCH001",
    "role": "parent",
    "session_id": "test123"
  }'
```

---

## Architecture

```
React Chat Widget → POST /chat → FastAPI → LanceDB + llama.cpp → Answer
                                     ↑
                              Folder Watcher (auto-ingests new docs)
```

## API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/chat` | Chat (non-streaming) |
| POST | `/chat/stream` | Chat (streaming SSE) |
| GET | `/health` | Health check |
| GET | `/documents/{school_id}` | List documents |
| POST | `/rescan/{school_id}` | Force rescan |
| GET | `/config/school/{school_id}` | School branding config |

## Configuration

All settings in `config.yaml`. Key ones:

- `server.api_key` — API key for authentication
- `schools.SCH001.docs_folder` — Where to watch for documents
- `rag.chunk_size` — Characters per chunk (default 500)
- `rag.top_k` — Number of chunks to retrieve (default 5)

## Role-Based Access

| Role | Access Level |
|------|-------------|
| parent | Only their child's class docs + general |
| teacher | All except admin_only |
| admin | Everything |
| super_admin | Everything |

## Supported File Types

PDF, DOCX, XLSX, PNG, JPG, TIF, TXT, MD

Scanned PDFs are automatically OCR'd (Tesseract).

## Stack

- Python + FastAPI (API)
- LanceDB (vector database, embedded)
- llama.cpp (inference engine)
- EmbeddingGemma 300M (embeddings)
- Gemma 4 E2B (chat responses)
- SQLite (metadata + sessions + audit)
- watchdog (folder monitoring)

All free. All open-source. All local. No cloud dependencies.
