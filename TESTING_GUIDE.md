# Testing Guide — Chalo Schools RAG Chatbot

> Run everything on your Windows machine. No Linux needed for testing.

---

## Prerequisites (One-Time Setup)

### 1. Model Files

Place these in the `models\` folder:

```
models\embeddinggemma-300m.gguf          ← Embedding model
models\gemma-4-E4B-it-qat-q4_0.gguf     ← Chat LLM

```

Download links:

- Embedding: [https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF](https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF)
- Chat: [https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf)

### 2. llama-server.exe

Download from [https://github.com/ggerganov/llama.cpp/releases](https://github.com/ggerganov/llama.cpp/releases) (Windows build). Place `llama-server.exe` in the project root folder.

### 3. Python Virtual Environment

```
cd D:\Downloads\rag-service\rag-service
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

```

### 4. Test Documents

Drop at least 1 PDF/DOCX/XLSX into `D:\school-docs\SCH001\` (Create the folder if it doesn't exist)

---

## Starting the Server

**Double-click **`start.bat` — launches all 4 services automatically:

| # | Service | Port | What It Does |
| --- | --- | --- | --- |
| 1 | Embedding server | 8080 | Converts text → vectors |
| 2 | Chat LLM | 11435 | Generates answers |
| 3 | Folder watcher | — | Auto-ingests new documents |
| 4 | FastAPI app | 8000 | Main API + frontend |

Wait ~15 seconds for models to load before testing.

---

## Test URLs (Open in Browser)

| What | URL |
| --- | --- |
| Health Check | [http://localhost:8000/health](http://localhost:8000/health) |
| Swagger API Docs | [http://localhost:8000/docs](http://localhost:8000/docs) |
| Admin Panel | [http://localhost:8000/static/admin/index.html](http://localhost:8000/static/admin/index.html) |
| Full-Page Chat | [http://localhost:8000/static/chat.html?school_id=SCH001](http://localhost:8000/static/chat.html?school_id=SCH001) |
| Dev Demo (SSE) | [http://localhost:8000/static/demo2.html](http://localhost:8000/static/demo2.html) |

---

## Test Flow (Step by Step)

### Step 1: Verify Services Running

Open [http://localhost:8000/health](http://localhost:8000/health) — should return JSON with `"status": "ok"`

### Step 2: Check Document Ingestion

1. Open **Admin Panel** → login with School: SCH001, API Key: `rkbala`
2. Go to **Documents** page
3. Your files should be listed with chunk counts
4. If not listed → click **"Rescan Folder"** and wait 30 seconds

### Step 3: Test Chat

1. Open **Full-Page Chat** ([http://localhost:8000/static/chat.html?school_id=SCH001](http://localhost:8000/static/chat.html?school_id=SCH001))
2. Ask a question about something in your test document
3. Verify you get a formatted answer

### Step 4: Test Admin Features

1. Go to **FAQs** → Add a test FAQ (e.g., "What are school timings?" → "8:00 AM to 2:30 PM")
2. Go to **Analytics** → Should show query count
3. Go to **Audit Log** → Your test questions should appear

### Step 5: Test Widget (Optional)

Create a test HTML file anywhere on your machine:

```html
<!DOCTYPE html>
<html>
<body>
  <h1>Test Page</h1>
  <script src="http://localhost:8000/static/widget/chatbot-widget.js"
    data-school-id="SCH001"
    data-color="#1a5276"
    data-title="School Assistant"
  ></script>
</body>
</html>

```

Open via [http://localhost:8000](http://localhost:8000) (NOT file://) — or just open the full-page chat instead.

---

## Troubleshooting

| Problem | Likely Cause | Fix |
| --- | --- | --- |
| "Model not found" on start | GGUF file missing or wrong filename | Check `models\` folder, names must match exactly |
| Health check fails | Server didn't start | Check terminal for Python errors |
| Chat gives no answer | LLM still loading | Wait 30 seconds after start.bat |
| "I don't have an answer" but doc has the info | See "Debug: Can't Answer" section below |  |
| CORS error in browser | Opening from file:// | Always open via [http://localhost:8000/static/](http://localhost:8000/static/)... |
| Admin login fails | Wrong API key | Use `rkbala` |
| Documents page empty | Watcher hasn't run yet | Click "Rescan Folder" or wait 5 min |
| Very slow responses (>60s) | CPU-only LLM inference | Normal for E4B on CPU — expect 15-45s |

---

## Debug: "Can't Answer" When Document Has the Info

If the chatbot says it can't answer but the document definitely contains the info, check in this order:

### Check 1: Is the document ingested?

- Admin Panel → Documents → Is your file listed?
- If NO → click "Rescan Folder"
- If YES but 0 chunks → the file parser couldn't extract text (corrupt PDF?)

### Check 2: Class filtering

- The system filters documents by class. If you're testing without a JWT token, the `class` field may be empty.
- When class is empty, you'll only see documents tagged as `"all"` classes.
- **Quick fix for testing:** The LLM auto-classifies documents during ingestion. If it wrongly tagged a document as "Class 10 only", parents without that class won't see it.

### Check 3: Verify chunks contain the text

Open Swagger ([http://localhost:8000/docs](http://localhost:8000/docs)) and call:

```
GET /documents/SCH001

```

Check that your file shows a reasonable chunk count (e.g., a 5-page PDF should have 10-30 chunks).

### Check 4: Test retrieval directly

In Swagger, call `/chat` with:

```json
{
  "message": "your question here",
  "school_id": "SCH001",
  "session_id": "test123",
  "role": "parent"
}

```

If `confidence` is very low (< 0.3) in the response, the embedding search isn't matching your query to the document chunks.

### Check 5: Chunk size issue

If relevant info spans a long paragraph, it may be split across chunks. Current chunk size is 500 characters. If needed, increase in `config.yaml`:

```yaml
rag:
  chunk_size: 800    # Try larger chunks
  chunk_overlap: 100 # Increase overlap too

```

Then rescan the folder (documents will be re-chunked).

---

## Stopping the Server

Press `Ctrl+C` in the terminal running start.bat.

To kill all background processes if terminal is closed:

```
taskkill /f /im llama-server.exe
taskkill /f /im python.exe

```

---

## Config Quick Reference

| Setting | Value | File |
| --- | --- | --- |
| API Key | `rkbala` | config.yaml |
| Chat LLM Port | 11435 | config.yaml |
| Embedding Port | 8080 | config.yaml |
| API Port | 8000 | config.yaml |
| School ID | SCH001 (PLG1) | config.yaml |
| Doc Folder | D:\school-docs\SCH001 | config.yaml (auto-detected) |
| Chunk Size | 500 chars | config.yaml |
| Max Tokens | 2048 | config.yaml |

