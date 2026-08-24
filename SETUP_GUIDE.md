# Chalo Schools RAG Chatbot — Complete Setup Guide

## Step-by-Step: From Zero to Running Chatbot

---

## Prerequisites Checklist

| # | What | How to Get It | Verify |
|---|---|---|---|
| 1 | Python 3.11+ | `winget install Python.Python.3.11` | `python --version` |
| 2 | llama.cpp | [Download](https://github.com/ggerganov/llama.cpp/releases) latest `llama-*-win-x64.zip` | `llama-server --version` |
| 3 | Tesseract OCR | [Download installer](https://github.com/UB-Mannheim/tesseract/wiki) (include Hindi/Tamil/Telugu/Marathi) | `tesseract --version` |
| 4 | Git (optional) | `winget install Git.Git` | `git --version` |

### Installing on WSL (Ubuntu)

```bash
# Python
sudo apt update && sudo apt install python3.11 python3.11-venv python3-pip -y

# Tesseract with Indic languages
sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-tam tesseract-ocr-tel tesseract-ocr-mar -y

# llama.cpp (build from source on Linux)
git clone https://github.com/ggerganov/llama.cpp
cd llama.cpp
make -j$(nproc)
sudo cp llama-server /usr/local/bin/
```

### Installing on Windows (for testing)

1. **Python:** Download from python.org → install → check "Add to PATH"
2. **llama.cpp:** Download `llama-*-win-x64.zip` from GitHub releases → extract → put `llama-server.exe` in `C:\tools\` → add to PATH
3. **Tesseract:** Run installer → select "Additional script data" → Hindi, Tamil, Telugu, Marathi → install to `C:\Program Files\Tesseract-OCR` → add to PATH

---

## Step 1: Copy the Project

Copy the entire `rag-service/` folder to your desired location:

```bash
# Example: put it at D:\rag-service (Windows) or /opt/rag-service (Linux)
cp -r rag-service/ D:\rag-service\
cd D:\rag-service
```

---

## Step 2: Create Virtual Environment & Install Packages

```bash
# Create venv
python -m venv venv

# Activate (Windows CMD)
venv\Scripts\activate

# Activate (WSL/Linux)
source venv/bin/activate

# Install packages
pip install -r requirements.txt
```

**Expected output:** All 15 packages install successfully in ~60 seconds.

---

## Step 3: Download Model Files

### Embedding Model — EmbeddingGemma 300M

Go to: https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF

Download the `.gguf` file (look for `embeddinggemma-300m-f16.gguf` or similar).

Save as: `models/embeddinggemma-300m.gguf`

### Chat LLM — Gemma 4 E2B Q4_K_M

Go to: https://huggingface.co/bartowski/google_gemma-4-E2B-it-GGUF

Download: `gemma-4-E2B-it-Q4_K_M.gguf`

Save as: `models/gemma-4-E2B-it-Q4_K_M.gguf`

### Verify

```bash
ls -lh models/*.gguf
# Should show two files, ~600MB + ~1.5GB
```

---

## Step 4: Configure

Edit `config.yaml`:

```yaml
server:
  api_key: "my-super-secret-key-12345"  # ← CHANGE THIS

schools:
  SCH001:
    name: "Your School Name"
    docs_folder: "D:/school-docs/SCH001"    # ← CHANGE THIS (use forward slashes even on Windows)
    primary_color: "#1a5276"
    fallback_message: "I do not have an answer to this question. Please contact the school for further information."
```

**Important:** Use forward slashes `/` in paths, even on Windows.

---

## Step 5: Create Document Folders

```bash
# Windows
mkdir D:\school-docs\SCH001\policies
mkdir D:\school-docs\SCH001\circulars

# WSL/Linux
mkdir -p /data/schools/SCH001/docs/policies
mkdir -p /data/schools/SCH001/docs/circulars
```

---

## Step 6: Drop Test Documents

Put 2-5 PDFs or DOCX files into `D:\school-docs\SCH001\policies\` or `circulars\`.

Any school documents will work — fee circulars, holiday notices, admission guidelines.

---

## Step 7: Run the Service

### Windows (open 4 terminal windows):

**Terminal 1 — Embedding Server:**
```cmd
llama-server.exe -m models\embeddinggemma-300m.gguf --port 8080 --embedding --parallel 4
```
Wait until you see "server listening" (~10 seconds).

**Terminal 2 — Chat LLM Server:**
```cmd
llama-server.exe -m models\gemma-4-E2B-it-Q4_K_M.gguf --port 8081 --parallel 4 --ctx-size 8192
```
Wait until you see "server listening" (~10 seconds).

**Terminal 3 — Folder Watcher:**
```cmd
cd D:\rag-service
venv\Scripts\activate
python -m app.watcher
```
You'll see it scanning your documents folder and ingesting files.

**Terminal 4 — API Server:**
```cmd
cd D:\rag-service
venv\Scripts\activate
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### WSL/Linux (single command):
```bash
chmod +x start.sh
./start.sh
```

---

## Step 8: Verify Everything Works

### 8a. Health Check
```bash
curl http://localhost:8000/health
```

Expected response:
```json
{
  "status": "ok",
  "embedding_server": "connected",
  "llm_server": "connected",
  "lancedb": "ok",
  "schools_configured": 3,
  "total_documents": 5,
  "total_chunks": 87
}
```

### 8b. Swagger UI
Open browser: **http://localhost:8000/docs**

You'll see the interactive API docs. Click on any endpoint to test.

### 8c. Ask a Question
```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: my-super-secret-key-12345" \
  -d '{
    "message": "What are the school timings?",
    "school_id": "SCH001",
    "role": "parent",
    "session_id": "test-user-1",
    "metadata": {"class": "10", "section": "A"}
  }'
```

Expected response:
```json
{
  "answer": "Based on the documents, the school timings are...",
  "sources": ["policies/school_timings.pdf"],
  "quote": "School begins at 8:00 AM...",
  "confidence": 0.89,
  "follow_up": ["What about Saturday schedule?", "Is there a half-day policy?"],
  "session_id": "test-user-1"
}
```

---

## Step 9: Integrate with Your React ERP

Add the `ChatWidget` component to your React app:

```jsx
import ChatWidget from './components/ChatWidget';

function App() {
  return (
    <div>
      {/* Your existing ERP UI */}
      
      {/* Add this one line */}
      <ChatWidget
        apiUrl="http://localhost:8000"
        apiKey="my-super-secret-key-12345"
        schoolId="SCH001"
        role={currentUser.role}           // from your ERP auth
        userMetadata={{ class: "10", section: "A" }}
        sessionId={currentUser.id}
      />
    </div>
  );
}
```

---

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `llama-server: command not found` | Not in PATH | Add llama.cpp folder to system PATH |
| `Connection refused on port 8080` | Embedding server not started | Start Terminal 1 first, wait for "listening" |
| `tesseract is not installed` | Tesseract not in PATH | Add `C:\Program Files\Tesseract-OCR` to PATH |
| `ModuleNotFoundError` | Venv not activated or package missing | `venv\Scripts\activate` then `pip install -r requirements.txt` |
| Empty answers | No documents ingested yet | Check Terminal 3 (watcher) — should show ingestion logs |
| `status: degraded` in health | One of the llama.cpp servers is down | Restart the crashed terminal |
| Very slow first query | Cold start — model loading into RAM | Normal. Second query will be fast. |
| OCR returns garbage text | Wrong language pack or low-quality scan | Set `ocr_languages` in config.yaml to match your docs |

---

## Day-to-Day Operations

### Adding New Documents
Just drop files into the school's docs folder. The watcher picks them up within seconds (real-time) or 5 minutes (backup scan).

### Removing Documents
Delete the file from the folder. Watcher removes all associated chunks automatically.

### Adding a New School
1. Add entry in `config.yaml` under `schools:`
2. Create the docs folder
3. Restart the API server (or call `POST /rescan/{school_id}`)

### Checking What's Ingested
```bash
curl -H "X-API-Key: your-key" http://localhost:8000/documents/SCH001
```

### Forcing a Rescan
```bash
curl -X POST -H "X-API-Key: your-key" http://localhost:8000/rescan/SCH001
```

### Viewing Audit Logs
The SQLite database at `data/metadata.db` contains all queries. Open with any SQLite viewer:
```bash
sqlite3 data/metadata.db "SELECT timestamp, role, question, answer FROM audit_log ORDER BY timestamp DESC LIMIT 10;"
```

---

## Production Deployment (Linux Server)

### 1. Set up systemd service

```bash
sudo cp rag-chatbot.service /etc/systemd/system/
sudo systemctl enable rag-chatbot
sudo systemctl start rag-chatbot
```

### 2. Set up HTTPS with Caddy

```bash
sudo apt install caddy
sudo tee /etc/caddy/Caddyfile << 'EOF'
rag.chaloschools.in {
    reverse_proxy localhost:8000
}
EOF
sudo systemctl restart caddy
```

### 3. Backup (cron)

```bash
echo "0 2 * * * tar -czf /backups/rag_\$(date +\%Y\%m\%d).tar.gz /opt/rag-service/data/" | crontab -
```

---

## Changing Models (Future)

### Swap Chat LLM
1. Download new `.gguf` file to `models/`
2. Stop llama-server on port 8081
3. Start with new model: `llama-server -m models/new-model.gguf --port 8081 --parallel 4`
4. Done. Zero code changes.

### Swap Embedding Model
1. Download new `.gguf` file to `models/`
2. Stop llama-server on port 8080
3. Start with new model: `llama-server -m models/new-embed.gguf --port 8080 --embedding`
4. **Re-ingest all documents:** `curl -X POST http://localhost:8000/rescan/SCH001`
5. Wait for re-ingestion to complete (~10-15 min for 1000 docs)

---

## File Map

```
rag-service/
├── app/
│   ├── __init__.py       # Package marker
│   ├── config.py         # Loads config.yaml → module-level constants
│   ├── models.py         # Pydantic schemas (ChatRequest, ChatResponse, etc.)
│   ├── parsers.py        # PDF/DOCX/Excel/Image → text (with OCR + table→markdown)
│   ├── db.py             # SQLite operations (doc tracking, sessions, audit)
│   ├── ingest.py         # Full pipeline: parse → chunk → embed → LanceDB
│   ├── query.py          # RAG: embed query → search → prompt → LLM → answer
│   ├── guardrails.py     # Input validation + output sanitization
│   ├── roles.py          # Role-based chunk filtering
│   ├── watcher.py        # Folder watcher (watchdog + periodic scan)
│   └── main.py           # FastAPI app with all routes
├── widget/               # React chat widget (for your ERP frontend)
│   ├── ChatWidget.jsx
│   └── ChatWidget.css
├── models/               # GGUF files (you download these)
├── data/                 # Auto-created (LanceDB + SQLite)
├── static/               # School logos
├── config.yaml           # ← EDIT THIS
├── requirements.txt
├── start.sh              # Linux/WSL launcher
├── start.bat             # Windows launcher
├── SETUP_GUIDE.md        # This file
└── README.md
```

---

*You're done. Drop files → ask questions → get answers. In any language. For any school.*
