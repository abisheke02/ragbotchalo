#!/bin/bash
# ─────────────────────────────────────────────────────────
# RAG Chatbot Service — Start Script
# Starts: embedding server, chat LLM, API server, folder watcher
# ─────────────────────────────────────────────────────────

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "╔════════════════════════════════════════════════╗"
echo "║  Chalo Schools RAG Chatbot Service            ║"
echo "╚════════════════════════════════════════════════╝"
echo ""

# Check if llama.cpp binary exists
if ! command -v llama-server &> /dev/null; then
    LLAMA_SERVER="./llama-server"
    if [ ! -f "$LLAMA_SERVER" ]; then
        echo "ERROR: llama-server not found. Please install llama.cpp."
        echo "  See: https://github.com/ggerganov/llama.cpp"
        exit 1
    fi
else
    LLAMA_SERVER="llama-server"
fi

# Check model files
EMBED_MODEL="models/embeddinggemma-300m.gguf"
CHAT_MODEL="models/gemma-4-E2B-it-Q4_K_M.gguf"

if [ ! -f "$EMBED_MODEL" ]; then
    echo "ERROR: Embedding model not found at $EMBED_MODEL"
    echo "  Download from: https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF"
    exit 1
fi

if [ ! -f "$CHAT_MODEL" ]; then
    echo "ERROR: Chat model not found at $CHAT_MODEL"
    echo "  Download from: https://huggingface.co/bartowski/google_gemma-4-E2B-it-GGUF"
    exit 1
fi

# Create data directories
mkdir -p data/lancedb

echo "Starting services..."
echo ""

# 1. Start embedding server
echo "[1/4] Starting embedding server (port 8080)..."
$LLAMA_SERVER \
    -m "$EMBED_MODEL" \
    --port 8080 \
    --embedding \
    --parallel 4 \
    --log-disable \
    &
EMBED_PID=$!
echo "  PID: $EMBED_PID"

# 2. Start chat LLM server
echo "[2/4] Starting chat LLM server (port 8081)..."
$LLAMA_SERVER \
    -m "$CHAT_MODEL" \
    --port 8081 \
    --parallel 4 \
    --ctx-size 8192 \
    --log-disable \
    &
LLM_PID=$!
echo "  PID: $LLM_PID"

# Wait for models to load
echo ""
echo "Waiting for models to load (10-15 seconds)..."
sleep 12

# 3. Warm up models
echo "[3/4] Warming up models..."
curl -s http://localhost:8080/embedding \
    -H "Content-Type: application/json" \
    -d '{"input": "warmup query"}' > /dev/null 2>&1 || echo "  ⚠ Embedding server not ready yet"

curl -s http://localhost:8081/v1/chat/completions \
    -H "Content-Type: application/json" \
    -d '{"messages":[{"role":"user","content":"hi"}],"max_tokens":5}' > /dev/null 2>&1 || echo "  ⚠ LLM server not ready yet"

echo "  Models warmed up ✓"
echo ""

# 4. Start Python API + watcher
echo "[4/4] Starting API server (port 8000) + folder watcher..."
python -m app.watcher &
WATCHER_PID=$!
echo "  Watcher PID: $WATCHER_PID"

uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 &
API_PID=$!
echo "  API PID: $API_PID"

echo ""
echo "╔════════════════════════════════════════════════╗"
echo "║  All services started!                        ║"
echo "║                                               ║"
echo "║  Embedding: http://localhost:8080              ║"
echo "║  Chat LLM:  http://localhost:8081              ║"
echo "║  API:        http://localhost:8000              ║"
echo "║  API Docs:   http://localhost:8000/docs        ║"
echo "║                                               ║"
echo "║  Folder watcher: running                      ║"
echo "╚════════════════════════════════════════════════╝"
echo ""
echo "Press Ctrl+C to stop all services."

# Trap Ctrl+C to kill all processes
cleanup() {
    echo ""
    echo "Shutting down..."
    kill $EMBED_PID $LLM_PID $API_PID $WATCHER_PID 2>/dev/null
    echo "All services stopped."
    exit 0
}
trap cleanup SIGINT SIGTERM

# Wait for any process to exit
wait
