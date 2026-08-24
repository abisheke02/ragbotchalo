# Chalo Schools RAG Chatbot — Project Overview

A local, multi-tenant AI chatbot that lets parents ask questions about school documents, circulars, and (eventually) homework — and get answers grounded only in real school content, scoped strictly to their own child's school, class, and identity.

---

## What it does

1. A school uploads documents (policies, circulars, rules) to a watched folder
2. The system automatically reads them, breaks them into searchable pieces, and tags each piece with who's allowed to see it (which school, which class, which student)
3. A parent asks a question in the chat widget
4. The system finds the most relevant pieces of content **that this specific parent is allowed to see**, and asks an AI model to answer using only that content
5. If nothing relevant is found, it honestly says so instead of guessing

---

## How to run it locally

Everything runs inside **WSL2 Ubuntu** on this machine (native Windows is blocked by Smart App Control — see Known Issues).

```
wsl -d Ubuntu-24.04
cd /mnt/d/1/rag-service
source venv_linux/bin/activate

# Start both AI model servers
python -m llama_cpp.server --model models/embeddinggemma-300m.gguf --port 8080 --embedding true > embed_linux.log 2>&1 &
python -m llama_cpp.server --model models/gemma-4-E4B-it-qat-q4_0.gguf --port 11435 > llm_linux.log 2>&1 &
sleep 15

# Start the main app (port 8001 — 8000 is taken by an unrelated Windows app on this machine)
uvicorn app.main:app --host 0.0.0.0 --port 8001 > api_linux.log 2>&1 &
sleep 8
curl -s http://localhost:8001/health
```

**Local URLs:**
- Admin panel: `http://localhost:8001/static/admin/index.html`
- API docs: `http://localhost:8001/docs`
- **Parent chat**: no longer a plain link — it requires a real login token now (see below)

**Getting a parent chat link:** the chat page no longer accepts a shared key (that was a security fix — see "What's done" below). Generate a proper test login link instead:
```
python generate_test_jwt.py --class 5 --student_id STU_TEST_1
```
This prints a full `http://localhost:8001/static/chat.html?school_id=...&token=...` URL — use that, not a plain `?school_id=` link, which now shows a "please log in via your parent portal" message instead of working.

---

## What's done and verified

| Area | Status |
|---|---|
| Core chat (ask a question, get a grounded answer with sources) | ✅ Live-tested |
| No-repeat-question detection | ✅ Live-tested |
| Word/character input limits | ✅ Live-tested |
| Welcome message + academic-year rule | ✅ Live-tested |
| Greeting/small-talk handling ("hi", "ok", "thanks", "bye") | ✅ Live-tested — replies naturally, skips search/AI entirely |
| "Contact school" honest fallback when nothing is found | ✅ Live-tested |
| **School isolation** (one school never sees another's data) | ✅ Live-tested |
| **Class isolation** (a Class 5 parent never sees Class 8 content) | ✅ Live-tested |
| **Student/sibling isolation** (private content never leaks to another student's parent) | ✅ Live-tested |
| **Branch isolation** (mechanism built, mirrors class isolation) | ✅ Unit-verified — no real branch-tagged content exists yet to test live against |
| Confidence score | ✅ Fixed (was broken, now accurate) |
| Confidence threshold enforcement | ✅ Done — a weak/uncertain match now auto-falls back to "I don't have an answer" instead of letting the AI guess |
| Stale/expired content awareness | ✅ Done — the AI is now told today's actual date and told to recognize past events as past |
| FAQ cache privacy scoping | ✅ Fixed (found + closed 2 separate leaks) |
| "Did you mean?" suggestions privacy scoping | ✅ Fixed |
| Document upload scanning for hidden manipulation attempts | ✅ Done — flags suspicious documents for admin review, doesn't block them |
| Admin panel login | ✅ Verified |
| **Admin key separated from parent-chat key** | ✅ Done — a leaked parent key can no longer reach admin functions |
| **API key removed from the public chat page entirely** | ✅ Done — the page now requires a real login link (JWT) to work at all; `generate_test_jwt.py` replaces it for local testing |
| JWT secret rotation | ✅ Done (still needs the real ERP-issued value before go-live) |
| **Automated test suite** | ✅ Done — 63 tests covering guardrails, all 4 isolation layers, confidence threshold, and FAQ cache scoping. Run with `python -m pytest -v`. |

## What's intentionally switched off

- **ERP homework/circular sync** — code is built and ready, but disabled until the real ERP login/API details are confirmed. Safe as-is; does nothing while off.

---

## Roadmap — things still to add

### Development
- Real ERP integration (circulars + homework) once the contract is confirmed
- Let a parent switch between multiple children without logging out
- Hybrid search (combine keyword matching with AI-meaning matching)
- Support more file types (PowerPoint, CSV)
- Reranking for better answer quality

### Service / Operations
- Real production deployment (domain + HTTPS)
- Scheduled automatic backups
- Uptime monitoring/alerts
- Audit log retention policy

### Security
- Fix a minor injection-style risk in how old content gets deleted from the database (LanceDB delete filter uses raw string interpolation)
- Get the real JWT signing secret from whoever manages ERP login
- Redact personal info from audit logs

### Related
- Write a non-technical operating guide for school staff

---

## Known environment issue

Windows Smart App Control blocks the AI engine and database library from running natively on this machine. Fixed by running everything inside WSL2 Ubuntu instead — see `SESSION_HANDOFF.md` for the full story of how this was diagnosed and worked around.

---

*For the full chronological history of every issue found and fixed, see `SESSION_HANDOFF.md` and `PROJECT_STATUS.md`.*
