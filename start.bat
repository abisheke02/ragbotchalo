@echo off
REM ─────────────────────────────────────────────────────────
REM RAG Chatbot Service — Windows Start Script
REM For development/testing on Windows
REM ─────────────────────────────────────────────────────────

echo ========================================
echo  Chalo Schools RAG Chatbot Service
echo  (Windows Development Mode)
echo ========================================
echo.

REM Check model files
if not exist "models\embeddinggemma-300m.gguf" (
    echo ERROR: Embedding model not found at models\embeddinggemma-300m.gguf
    echo   Download from: https://huggingface.co/ggml-org/embeddinggemma-300M-GGUF
    pause
    exit /b 1
)

if not exist "models\gemma-4-E4B-it-qat-q4_0.gguf" (
    echo ERROR: Chat model not found at models\gemma-4-E4B-it-qat-q4_0.gguf
    echo   Download from: https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf
    echo   Place the .gguf file in the models\ folder.
    exit /b 1
)

REM Create data dirs
if not exist "data\lancedb" mkdir data\lancedb

echo [1/4] Starting embedding server (port 8080)...
start /B "" llama-server.exe -m models\embeddinggemma-300m.gguf --port 8080 --embedding --parallel 4 --batch-size 2048 --ubatch-size 2048

echo [2/4] Starting chat LLM server (port 11435)...
start /B "" llama-server.exe -m models\gemma-4-E4B-it-qat-q4_0.gguf --port 11435 --parallel 4 --ctx-size 8192 -ngl 0

echo.
echo Waiting for models to load (15 seconds)...
timeout /t 15 /nobreak > nul

echo [3/4] Starting folder watcher...
start /B "" python -m app.watcher

echo [4/4] Starting API server (port 8000)...
echo.
echo ========================================
echo  API:       http://localhost:8000
echo  API Docs:  http://localhost:8000/docs
echo  Embedding: http://localhost:8080
echo  Chat LLM:  http://localhost:11435
echo ========================================
echo.
echo Press Ctrl+C to stop.
echo.

python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
