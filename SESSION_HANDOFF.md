# Session Handoff — Chalo Schools RAG Chatbot

## How to Continue in a New Chat

Start a new chat and say:
> "Continue with the Chalo Schools RAG Chatbot project at `d:\1\rag-service`. Read SESSION_HANDOFF.md for context."

(Note: project folder moved from `D:\Downloads\rag-service\rag-service` to `d:\1\rag-service` at some point after the 2026-06-14 session — the old venv's base Python interpreter no longer existed on this machine either; a fresh `venv_new` was created with Python 3.12 during the 2026-07-23 session. `lancedb` and `models\llama-server.exe` are blocked by Windows Smart App Control on the native Windows side of this dev machine — **resolved 2026-07-24 by running the full stack inside WSL2 Ubuntu-24.04 instead**, where SAC doesn't apply. See the 2026-07-24 entry below for the full setup and a top-to-bottom production-readiness pass.)

---

## 📖 The Bible (Non-Negotiable Rules)

| # | Rule | Detail |
|---|------|--------|
| 1 | **Zero CLI / Zero Config Files** | Admin does everything from a web UI. No terminal, no YAML editing, no README needed to operate. |
| 2 | **VAPT-hardened** | JWT HS256 auth, rate limiting, input sanitization, HTTPS enforced, CSP headers, no exposed secrets, CORS whitelist (chaloschools.in only), audit trail. |
| 3 | **Multi-tenant isolation** | School A cannot see School B's data. `school_id` derived from JWT only — never from user input. Separate LanceDB tables per school. |
| 4 | **Per-branch admin** | Each school/branch has its own admin panel for FAQs, analytics, branding, audit logs. |
| 5 | **Layman-proof** | Zero SW development experience in the team. If it needs a README to explain, it's not done. Every feature must be self-explanatory via UI. |
| 6 | **Never overwrite files** | Use `file_edit` (surgical patches) for existing files. `file_write` only for new files. |
| 7 | **Document upload = school's responsibility** | Schools upload docs via their ERP (circulars, homework, etc.). Files land in a watched folder per school. Watcher auto-ingests. Admin panel does NOT upload docs — it only manages FAQs, analytics, branding. |

### Additional Standing Instructions:
- **No hardcoded school names** in source code
- **Single process** — FastAPI serves everything (API + static frontend) on one port
- **All local** — No cloud dependencies. All models run locally via llama.cpp.
- **Update docs after every task** — After completing each prompt/task, update SESSION_HANDOFF.md and PROJECT_STATUS.md.

---

## ✅ Project Status: ALL PHASES COMPLETE

| Phase | Description | Status |
|-------|-------------|--------|
| Phase 0 | Core RAG pipeline (basic chat) | ✅ DONE |
| Phase 1 | Backend hardening (JWT, FAQ cache, rate limiting, security) | ✅ DONE |
| Phase 2 | Admin Panel UI (single-file HTML) | ✅ DONE |
| Phase 3 | Parent Chat UI (widget + full-page) | ✅ DONE |
| Phase 4 | Production deployment (Caddy, systemd, backups) | ✅ DONE |
| Phase 5 | Enhanced features (suggestions, email alerts, FAQ import/export) | ✅ DONE |

### Remaining Before Go-Live:
- [ ] Place Gemma 4 E4B GGUF model in `/opt/rag-service/models/` on Linux server
- [ ] Change JWT secret from dev value to strong random string
- [ ] Change API key from `rkbala` to strong secret
- [ ] Point DNS `rag.chaloschools.in` → server IP (A record)
- [ ] Provide ERP API endpoint for document scoping (currently disabled)
- [ ] Configure SMTP email settings in config.yaml or admin panel
- [ ] Verify auto-generated FAQs produce results after rescan (check LLM raw response in logs)
- [ ] Test parent feedback flow end-to-end (👍👎 in chat → admin Feedback page)

---

## 📅 Last Session: 2026-08-03/04 (dev-side hardening round — 7 items from the Go-Live checklist)

Following the Go-Live Readiness checklist (published as an artifact), the user asked to build every dev-side item that doesn't depend on the ERP team. All 7 done and verified (unit-tested, byte-compiled, and live-confirmed in WSL where practical):

1. **Small-talk/greeting handling** — `guardrails.py`'s new `check_greeting()` recognizes bare "hi"/"ok"/"thanks"/"bye" (regex-anchored so "ok what time does school start" still goes through normally) and replies naturally without touching search or the LLM. Wired into both `/chat` and `/chat/stream` in `main.py`.
2. **Stale/expired dates fixed** — `query.py`'s `build_system_prompt()` now tells the AI today's actual date (rule 10, plus a new `_ordinal_date()` helper for the "7th August 2026" style already used elsewhere) so it can recognize when a document's date has already passed instead of blindly repeating "tomorrow" from old text.
3. **Admin key separated from parent-chat key** — new `admin_api_key` in `config.yaml`/`config.py` (`ADMIN_API_KEY`), `admin.py`'s `require_admin()` now checks it instead of the shared `API_KEY`. Live-verified: the old parent key now gets 403 on admin endpoints, only the new key works.
4. **Branch-level isolation built** — mirrors exactly how `student_ids`/`source_type` were added in the previous session: new `branch` field in `ingest.py`'s `SCHEMA` + `_SCHEMA_MIGRATIONS` (JSON list, default `["all"]`), tagged on every ingested record and every `erp_sync.py` record, checked in `roles.py`'s `filter_chunks_by_role()` alongside the existing class check. No real branch-tagged content exists yet (single-branch schools currently) — unit-verified with fabricated Main Campus / North Campus test chunks, same bootstrapping situation `student_ids` was in before.
5. **Confidence threshold now enforced** — `query.py`'s `retrieve()`: a match below `MIN_SIMILARITY` (previously computed but never acted on) is now treated as "nothing found" and gets the honest fallback, instead of letting the LLM attempt an answer from a weak match.
6. **Document injection scanning at ingestion** — `guardrails.py`'s `INJECTION_PATTERNS` extracted into a shared `check_text_for_injection()`, used by both `check_input()` (live messages, existing) and a new call in `ingest.py`'s `ingest_file()` (new) that scans full document text after parsing. Flag-only per the user's decision — logs a warning, still ingests normally, since blocking risked false-positiving a legitimate circular.
7. **API key fully removed from the public frontend** — `static/chat.html` and `static/widget/chatbot-widget.js` no longer have any hardcoded key anywhere (confirmed via grep — zero matches). Without a JWT (`?token=...` / `data-jwt`), both now show "please open this chat from your parent portal" and disable the input, instead of silently authenticating with a shared key. **New: `generate_test_jwt.py`** signs a real JWT using the project's actual `JWT_SECRET` (same HS256 construction `auth.py` verifies) — this is now the way to get a working test link for local development, replacing the old key-based testing. Round-trip verified against the real `decode_jwt()`/`extract_claims()`.

**API port note:** the app now runs on **8001**, not 8000 — an unrelated Windows app ("Founder Jarvis") occupies 8000 on this machine.

**Not done this round (flagged, not forgotten):** the LanceDB delete-by-filename injection risk (`table.delete(f"source = '{filename}'")` uses raw string interpolation) — noted in the Go-Live checklist but not part of this batch.

---

## 📅 Session: 2026-07-24 (production-readiness pass — WSL, live testing, 2 bugs found & fixed)

### Goal: get this to a "production-ready handoff" state within a 2-day deadline.

### Environment: moved off native Windows entirely, onto WSL2 Ubuntu-24.04
- Windows Smart App Control blocks `llama-server.exe` and LanceDB's native extension — unfixable on the Windows side (SAC has no per-file allowlist, only a global one-way switch the user chose not to flip).
- **Fix: run the whole stack inside WSL2 Ubuntu-24.04** instead, where SAC doesn't apply (different kernel, different binary format). Project files are reachable unchanged at `/mnt/d/1/rag-service`.
- Per manager guidance, avoided downloading `llama-server.exe` from GitHub (hard to audit) — used `pip install llama-cpp-python[server]` instead, an auditable PyPI package. Serves an OpenAI-style API (`/v1/chat/completions`, `/v1/embeddings`) instead of llama.cpp's own paths — `config.yaml`'s `embedding_url` was updated from `/embedding` to `/v1/embeddings` accordingly (no code change needed, `embed_texts()` already handled OpenAI-style responses).
- A separate Python environment, `venv_linux`, was created inside WSL (the Windows `venv`/`venv_new` don't work there — different OS, different binaries).
- **To start everything from scratch** (e.g. a new day): `wsl -d Ubuntu-24.04` from Windows cmd, then `cd /mnt/d/1/rag-service && source venv_linux/bin/activate`, then start the embedding server (port 8080), chat server (port 11435), then `uvicorn app.main:app --host 0.0.0.0 --port 8000`. Full commands in the journal artifact referenced below. Check `curl -s http://localhost:8000/health` first — if it responds, everything's already running.

### Bug #1 found & fixed: confidence score returned near-zero (`~1.6e-6`) on live queries
- **Cause**: the 938 existing chunks were embedded months ago via `llama-server.exe`, which normalizes embeddings to unit length. The new `llama-cpp-python` engine returns raw, unnormalized embeddings (length ~785 vs. the stored chunks' length of exactly 1.0) — a huge scale mismatch that broke the distance-based confidence formula, even though ranking/retrieval quality was unaffected.
- **Fix**: `ingest.py`'s `embed_texts()` now L2-normalizes every embedding it returns, regardless of which engine produced it. No re-embedding of existing data needed — it was already normalized correctly.
- **Verified live**: confidence now returns sane values (e.g. `0.49`, `0.57`) instead of near-zero.

### Bug #2 found & fixed: FAQ cache had no class/student scoping (found while live-testing isolation)
- **How it was found**: while proving class/student isolation live (see below), a Class-5-specific test answer leaked into a request with no class set. Root cause: `faq_cache.py` caches an answer keyed only on `school_id` + question-text similarity — it has no idea whether the underlying content was restricted to a specific class, student, or category, so it replays cached answers to *anyone* asking a similar question regardless of their actual access rights.
- **Fix**: added `query.py`'s `_is_safe_to_cache()` — an answer is only ever written to the FAQ cache if every chunk it was built from is tagged `classes: ["all"]` AND `student_ids: ["all"]` AND isn't `admin_only`/`teacher_only`. Wired into `main.py`'s `/chat` endpoint before calling `_faq_cache.record_question(...)`.
- **Verified live**: inserted temporary test chunks (`insert_isolation_test.py`) with real class/student tags, proved via `/debug/query` (bypasses cache) that the retrieval+role filter was always correct, then proved via real `/chat` calls (after clearing the poisoned cache with `POST /admin/faq/{school}/clear-cache`) that a Class 5 parent only ever gets Class 5 content, a Class 8 parent only ever gets Class 8 content, and a non-matching parent never sees another student's private content. Cleaned up test data afterward with `cleanup_isolation_test.py`.

### Secrets replaced
- `server.api_key`: was the well-known dev value `"rkbala"` — replaced with a random 32-byte value, generated via `secrets.token_urlsafe()`. Also updated in `static/chat.html` and `static/widget/chatbot-widget.js`, which had it hardcoded as a fallback for when no JWT is present — **note this means an API key is still visible to anyone who views the frontend's page source**. That's a pre-existing architecture pattern (dev/testing fallback), not something introduced or fully fixed this session — worth a real fix before any public deployment (JWT-only for the public frontend; a separate, never-frontend-exposed key for admin-only endpoints).
- `jwt.secret`: was the placeholder string `"change-me-to-erp-shared-secret"` — replaced with a random value, but **this one cannot be finalized unilaterally**. It must match whatever secret the real Chalo ERP uses to sign parent login tokens, or JWT auth will reject every real login. Needs coordination with whoever owns that system before go-live.

### Live-verified this session (previously only unit-tested)
- LanceDB schema migration (`add_columns` backfilling `source_type`/`student_ids`) — ran clean against the real 938-chunk dataset.
- Full `/chat` and `/chat/stream` pipeline against real data, in a real browser.
- School isolation, class isolation, and student/sibling isolation — all proven via both `/debug/query` (raw pipeline) and real `/chat` calls.
- The Do's/Don'ts intro (rag_rules #4) fires correctly on a session's first message.
- The repeat-question detector (rag_rules #1) fires correctly on a genuine repeat.

### Bug #3 found & fixed: "did you mean?" suggestions also bypassed the privacy filter
- **How it was found**: live-testing the sibling-isolation scenario, a fallback answer correctly refused to reveal a private student's info — but the `"suggestions"` field right next to it hinted at exactly that private content ("Which roll number has an individual remedial project due?").
- **Cause**: `app/suggestions.py`'s `get_suggestions()` had a comment reading `# Search LanceDB for nearest chunks (ignoring role filter - just find what exists)` — a deliberate bypass written before per-student private content existed, now a real leak now that it does.
- **Fix**: `get_suggestions()` (and the unused-but-present `get_keyword_suggestions()`) now accept `role`/`user_metadata` and run results through `roles.filter_chunks_by_role()` before generating suggestions — same filter the main answer already used. `main.py`'s call site updated to pass them through.

### Bug #4 found & fixed: FAQ cache had no class scoping either (deeper version of Bug #2)
- **How it was found**: after fixing Bug #2 (write-time safety check), live-testing still showed a Class 8 parent getting a stale "I do not have an answer" for a question that *should* have found real Class 8 content (proven separately via the suggestions engine finding it correctly). Root cause: `faq_cache.py`'s `CacheEntry`/`lookup()`/`record_question()` had **no class or student field in the data model at all** — caching was keyed purely on `school_id` + question-text similarity. Bug #2's fix only stopped *writing* class/student-specific *answers* to the cache; it didn't stop a generic "not found" fallback (which is always `cacheable: True`) from being written once and then wrongly replayed to a *different* class later, since retrieval results genuinely differ by class.
- **Fix**: added a `class_context` field to `CacheEntry`, threaded it through `lookup(query_embedding, school_id, class_context)` and `record_question(..., class_context)`, and updated the SQLite table's UNIQUE constraint from `(school_id, question)` to `(school_id, question, class_context)` (via a one-time table-rebuild migration in `_ensure_table()`, since SQLite can't ALTER a UNIQUE constraint directly). `main.py` now passes `metadata.get("class", "")` at both `lookup()` call sites (chat + chat/stream) and the one `record_question()` call site. Old pre-migration cache entries have no class info and were cleared out (`clear-cache`) rather than trusted.
- **Note:** admin-managed FAQs (`add_admin_faq`) intentionally keep `class_context=""` (empty) since those are meant to answer everyone — only auto-cached, LLM-generated answers are class-scoped.

### Admin panel
- Login checked and working: `http://localhost:8000/static/admin/index.html`, select school + enter the (rotated) API key.

### Still not done (intentionally, given the 2-day scope)
- **ERP circular/homework sync is still disabled by default** (`erp.base_url` empty in `config.yaml`) — safe to leave that way; the code is dormant until someone sets a real base URL.
- Real ERP circular contract is ~60% known (see Phase 7b / Confirmed Requirements below) but auth and response shape are still unconfirmed — don't enable ERP sync until that's resolved.
- The frontend API-key-in-JavaScript pattern (see "Secrets replaced" above) needs a real fix before public/production traffic, not just a key rotation.

### Full chronological detail
A complete problem → cause → fix journal covering this entire multi-day effort (from the first Windows blocker through both bugs above) was published as an artifact — ask the user for the link if picking this up fresh, or regenerate one by reviewing this file plus `PROJECT_STATUS.md`'s Phase 7/7b sections.

---

## 📅 Session: 2026-07-23 (part 2 — ERP circular/homework sync + student-level scoping)

### What Was Done:
Built rag_rules.txt #5 (homework/circular coverage) and #7 (block sibling data) together, against an **assumed ERP contract** (real one still TBD — see Open Questions). These were built together because #7 was moot without #5: there's no student-specific content to leak until homework sync exists.

1. **Data model**: `ingest.py`'s LanceDB `SCHEMA` gained two fields — `source_type` (`"document"`/`"circular"`/`"homework"`) and `student_ids` (JSON list, `["all"]` = class-wide). `get_table()` now calls a new `_ensure_schema()` that backfills these onto existing on-disk tables via `table.add_columns()` (lancedb 0.34 supports this) so old data doesn't need re-ingestion. `ingest_file()` tags every document chunk `source_type="document"`, `student_ids=["all"]` (no behavior change for existing docs).
2. **New `app/erp_sync.py`**: `fetch_circulars`/`fetch_homework` (pull-based GET, same fail-open pattern as the pre-existing `erp_client.get_allowed_documents`) and `sync_circulars`/`sync_homework` (embed + index into the same per-school LanceDB table as documents, replace-on-resync keyed by `circular_id`/`homework_id`). **The exact request/response shape is assumed** — documented as a docstring in the file, modeled on the PRD's field names. Swap the two `fetch_*` functions' parsing once the real ERP endpoint is confirmed; everything downstream (chunking, embedding, indexing, student scoping) doesn't need to change.
3. **`roles.py`**: `filter_chunks_by_role()` now also checks `student_ids` for parents — a chunk whose `student_ids` isn't `["all"]` requires the requesting parent's `student_id` (from JWT) to be in that list, or it's excluded. This is what actually closes rag_rules #7 for anything student-scoped (unit-verified: a parent in the same class as another student, without a matching `student_id`, does not see that student's homework chunk).
4. **Periodic + manual sync**: `watcher.py`'s existing periodic loop now also calls ERP sync, gated by its own `erp.sync_interval_minutes` (default 10) via a last-synced timestamp, independent of the folder-scan interval. New endpoint `POST /sync-erp/{school_id}` mirrors the existing `/rescan/{school_id}` pattern (background thread, same auth).
5. **Known simplification** (flagged, not hidden): FR-HW-04's date-based queries ("due tomorrow") rely on the LLM's existing date-awareness system-prompt rule rather than a separate structured date-filter path — due/issued dates are embedded directly in the chunk text. Revisit if real usage shows this isn't precise enough.

### Config additions:
- `erp.circulars_endpoint: "/api/school/{school_id}/circulars"`
- `erp.homework_endpoint: "/api/school/{school_id}/homework"`
- `erp.sync_interval_minutes: 10`

### Still not run end-to-end (same environment blocker as before):
Verified via unit tests only (`roles.py` student filter, `erp_sync.py` text-building) plus `py_compile` on every changed file. **Not yet confirmed live**: the `add_columns()` schema migration against the real on-disk tables in `data/lancedb/`, or an actual sync against a real/mock ERP endpoint. Do this first once `lancedb`/`llama-server.exe` are runnable.

---

## 📅 Last Session: 2026-07-23 (part 1 — rag_rules.txt quick wins)

### What Was Done:
1. **PRD gap analysis** (`PRD_GAP_ANALYSIS.md`) — compared the codebase against a new "Parent Chatbot for School ERP" PRD/FRD document and a `rag rules.txt` checklist of 7 behavior rules. Biggest finding: **sibling/classmate data isolation is currently broken** — `roles.py` filters chunks by `class` only, with no `student_id` field anywhere in the data model, so two parents whose children share a class can see identical content. Flagged as high priority since it conflicts with the Bible's multi-tenant isolation rule.
2. **Implemented 3 of the 7 rag_rules.txt items** (the ones with no ERP/data-model dependency):
   - **No repeat questions**: `guardrails.check_repeat_question()` — if a parent re-asks a question already in the session history, the stored answer is returned instantly (prefixed with a note) instead of re-running the RAG/LLM pipeline. Wired into both `/chat` and `/chat/stream` in `main.py`, checked before the FAQ-cache embedding call to avoid wasted embedding calls on repeats.
   - **Chat word limit**: `guardrails.check_input()` now also rejects messages over `MAX_INPUT_WORDS` (new config value, default 100), in addition to the existing 1000-character cap.
   - **Do's/Don'ts intro + academic-year scoping**: `query.build_intro_message()` returns a one-time onboarding message (what the assistant can/can't help with) attached to the response via a new `intro` field on `ChatResponse`, populated only when the session's history is empty. Separately, `build_system_prompt()` gained a rule instructing the LLM to only answer about the current academic year (`CURRENT_ACADEMIC_YEAR` config value) — **this is a soft, prompt-level instruction only**, since there's no `academic_year` field on documents/chunks to hard-filter by.
3. **Not implemented (structural, deferred)**: rag_rules #5 (live homework/circular/event sync — needs ERP integration) and #7 (hard sibling-data blocking — needs a `student_id` field added to the LanceDB schema + retrieval filtering, not just a prompt instruction).
4. Decision: kept the two new settings (`max_input_words`, `current_academic_year`) in `config.yaml`, consistent with how `chunk_size`/`top_k`/`temperature` already work — user confirmed this is fine for now rather than adding an Admin Panel settings page (which only `email_alerts` currently has).

### Known Environment Issue (this dev machine only):
Windows **Smart App Control** blocks `models\llama-server.exe` and LanceDB's native `_lancedb.pyd` extension from running/importing (both are unsigned). This is a global, one-way OS toggle (can't be re-enabled without a clean Windows reinstall if disabled) — not fixed, not worked around. As a result, the new code in this session was verified by: (a) unit-testing the pure-Python functions in `guardrails.py` directly, (b) stubbing `app.ingest` to exercise `query.py`'s prompt-building functions without importing `lancedb`, and (c) `py_compile` on all changed files. **The full FastAPI app has not been run end-to-end since the move to this machine** — do that first on a machine/environment where the two files aren't blocked.

### Key Config Changes (in effect):
- `rag.max_input_words: 100` — new, rejects questions over this word count
- `rag.current_academic_year: "2026-2027"` — new, used in the system prompt and the session-start intro message

### API Changes:
- `ChatResponse` gained an `intro: str = ""` field (non-streaming) — non-breaking for existing consumers
- `/chat/stream` SSE gained an `"intro"` event, sent once before the first `"token"` event on a new session — existing listeners that only handle `"token"`/`"done"` ignore it safely

---

## 📅 Previous Session: 2026-06-14

### What Was Done:
1. **Bug fixes**: Telephone query not answering (chunk_size + force rescan), FAQ delete "0 not found", admin login broken (JS syntax error), FAQ gen returning 0
2. **Auto-FAQ improvements**: Edit modal with classes/expiry, LLM auto-expiry detection, softened prompt rules
3. **New features**: Capture all Q&A immediately (cache threshold=1), parent feedback 👍👎, enhanced analytics (trends, peak hours, satisfaction)
4. **UI redesign**: Modern WhatsApp/iMessage-style chat.html and Intercom-style widget

### Key Config Changes (in effect):
- `chunk_size: 1000` (was 500), `chunk_overlap: 100` (was 50), `top_k: 8` (was 5)
- `AUTO_CACHE_MIN_HITS = 1` (was 3) — all Q&A cached immediately
- Embedding server: `--batch-size 2048 --ubatch-size 2048` (was default 512)
- Rescan endpoint now forces re-ingestion (`force=True`)

### New API Endpoints:
| Method | Path | Purpose |
|--------|------|---------|
| POST | `/chat/feedback` | Parent submits 👍👎 on answer |
| GET | `/admin/feedback/{school_id}` | List feedback + stats |
| GET | `/admin/analytics/{school_id}/trends` | Daily query counts (30 days) |
| GET | `/admin/analytics/{school_id}/peak-hours` | Hourly query distribution |
| GET | `/admin/analytics/{school_id}/satisfaction` | Thumbs up/down percentage |

### New DB Tables:
- `feedback` (id, school_id, session_id, question, answer, rating, comment, created_at)
- `auto_faqs.expires_at` column added (nullable TEXT, ISO date)

---

## Tech Stack

| Component | Technology | Port |
|-----------|-----------|------|
| Backend | Python 3.11, FastAPI, SQLite (WAL), LanceDB | 8000 |
| Chat LLM | Gemma 4 E4B QAT Q4 via llama.cpp | 11435 |
| Embedding | Nomic Embed Text v1.5 Q8 via llama.cpp | 8080 |
| Reverse Proxy | Caddy (auto-HTTPS, Let's Encrypt) | 80/443 |
| File Watching | watchdog (real-time + periodic 5-min scan) | — |
| Auth | JWT HS256 from Chalo Schools ERP | — |
| Streaming | SSE (sse-starlette) | — |

---

## Full File Map

```
D:\Downloads\rag-service\rag-service\
├── app/
│   ├── __init__.py
│   ├── admin.py          # Admin API: FAQ CRUD, analytics, audit (APIRouter)
│   ├── auth.py           # JWT decode + verify (HS256), dev fallback via API key
│   ├── config.py         # Loads config.yaml + env vars
│   ├── db.py             # SQLite (documents, sessions, audit_log, conversation_stats)
│   ├── erp_client.py     # ERP API client (disabled when base_url empty, TTL cache)
│   ├── faq_cache.py      # FAQ cache (in-memory + SQLite, cosine sim > 0.92, auto-cache after 3 hits)
│   ├── suggestions.py    # "Did you mean?" — generates related answerable questions on fallback
│   ├── email_alerts.py   # Email notifications for unanswered questions (SMTP, background thread)
│   ├── faq_generator.py  # Auto-generates FAQ pairs from ingested docs (LLM), class-filtered
│   ├── guardrails.py     # Input/output sanitization, prompt injection detection
│   ├── ingest.py         # Parse → chunk → embed → store in LanceDB
│   ├── main.py           # FastAPI app, routes (/chat, /health, /documents, /rescan), middleware
│   ├── models.py         # Pydantic schemas
│   ├── parsers.py        # PDF/DOCX/XLSX/TXT parsing + normalize_text()
│   ├── query.py          # RAG pipeline (embed → search → filter → LLM → format_answer)
│   ├── roles.py          # Role-based chunk filtering
│   ├── security.py       # Rate limiting (30/min chat, 60/min admin) + security headers
│   └── watcher.py        # Folder watcher (watchdog + periodic scan)
├── static/
│   ├── admin/
│   │   └── index.html    # Admin Panel (single-file app: login, dashboard, FAQs, analytics, audit, settings)
│   ├── widget/
│   │   └── chatbot-widget.js  # Embeddable floating widget (<script> tag, configurable)
│   ├── chat.html         # Full-page parent chat (sidebar + quick actions)
│   ├── demo.html         # Original dev demo
│   └── demo2.html        # Improved demo with markdown rendering
├── deploy/
│   ├── Caddyfile         # HTTPS reverse proxy config (auto Let's Encrypt)
│   ├── chatbot.service   # systemd: FastAPI app (4 workers, auto-restart)
│   ├── llm-server.service     # systemd: Gemma 4 E4B on port 11435
│   ├── embedding-server.service  # systemd: Nomic embed on port 8080
│   ├── monitor.sh        # Health check every 5 min (cron), email on failure
│   ├── DISASTER_RECOVERY.md   # Full DR plan: scenarios, recovery steps, testing schedule
│   ├── backup.sh         # Daily backup: SQLite + LanceDB → tar.gz, 30-day retention
│   └── DEPLOYMENT_GUIDE.md    # 12-step guide for fresh Ubuntu server
├── config.yaml           # Server + school + RAG + JWT + ERP settings
├── data/                 # LanceDB + SQLite databases (runtime)
├── models/               # GGUF model files (not in repo)
├── requirements.txt
├── start.bat             # Windows dev launcher (all services)
├── SESSION_HANDOFF.md    # ← This file
└── PROJECT_STATUS.md     # Detailed task tracker
```

---

## Architecture Flows

### Document Ingestion:
```
School ERP uploads file → lands in /opt/school-docs/{SCHOOL_ID}/
  → watcher.py detects (real-time via watchdog OR periodic 5-min scan)
  → parsers.py extracts text (PyMuPDF for PDF, python-docx for DOCX, openpyxl for XLSX)
  → normalize_text() fixes OCR spacing artifacts
  → LLM classifies metadata (classes, category) via extract_metadata()
  → Text chunked (500 chars, 50 overlap)
  → Chunks embedded via embedding server (port 8080)
  → Stored in LanceDB (per-school table) + SQLite metadata
```

### Chat Flow:
```
Parent asks question → JWT decoded (school_id, class, section, branch, student_name)
  → Rate limit check (30 req/min per IP)
  → Check FAQ cache (cosine similarity > 0.92)
    → HIT: instant answer from cache
    → MISS: continue to RAG...
  → [Optional] Call ERP API: GET /api/student/{student_id}/documents
    → Returns allowed file list for this student (10-min TTL cache)
  → Embed query → search LanceDB (school table)
  → Filter chunks: by role + class + allowed files
  → Build prompt (system + context + history + question)
  → Call Gemma 4 E4B (port 11435)
  → format_answer() post-processing
  → Response returned (or streamed via SSE)
  → Saved to session history + audit log
  → FAQ auto-cache check (3+ hits → cached)
```

---

## Frontend Access URLs

| UI | URL | Auth |
|----|-----|------|
| Admin Panel | `https://rag.chaloschools.in/static/admin/index.html` | School dropdown + API key |
| Full-Page Chat | `https://rag.chaloschools.in/static/chat.html?token=JWT&school_id=SCH001` | JWT in URL param |
| Floating Widget | Embed `<script>` tag on any page | JWT via `data-jwt` attribute |
| Dev Demo | `https://rag.chaloschools.in/static/demo2.html` | API key header |

### Widget Embed Code:
```html
<script src="https://rag.chaloschools.in/static/widget/chatbot-widget.js"
  data-school-id="SCH001"
  data-jwt="eyJ..."
  data-color="#1a5276"
  data-title="School Assistant"
  data-welcome="Hi! Ask me anything about school."
  data-student-name="Rahul Kumar"
></script>
```

---

## API Endpoints Summary

### Public (JWT required):
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/chat` | Send chat message, get answer |
| POST | `/chat/stream` | SSE streaming response |
| GET | `/health` | Basic health check |

### Admin (API key required):
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/admin/faq/{school_id}` | List all FAQs |
| POST | `/admin/faq` | Create admin FAQ |
| PUT | `/admin/faq/{id}` | Update FAQ |
| DELETE | `/admin/faq/{id}` | Delete FAQ |
| GET | `/admin/analytics/{school_id}?days=N` | Usage stats |
| GET | `/admin/analytics/{school_id}/top-questions?limit=N` | Top questions |
| GET | `/admin/audit/{school_id}?limit=N` | Audit log |
| POST | `/admin/faq/{school_id}/clear-cache` | Clear auto-cached entries |
| GET | `/admin/health` | Detailed health |
| GET | `/documents/{school_id}` | List ingested documents |
| GET | `/admin/faq/{school_id}/export` | Download FAQs as Excel (.xlsx) |
| POST | `/admin/faq/{school_id}/import` | Upload Excel to bulk-import FAQs |
| GET | `/admin/settings/email` | Get email alert config |
| POST | `/admin/settings/email` | Update email alert settings |
| POST | `/rescan/{school_id}` | Trigger folder rescan |
| GET | `/chat/suggested-questions` | Auto-generated FAQs filtered by class (for sidebar) |
| POST | `/generate-faqs/{school_id}` | Generate FAQs for all ingested docs (background) |
| GET | `/admin/auto-faqs/{school_id}` | List auto-generated FAQs |
| PUT | `/admin/auto-faqs/{id}` | Edit auto-generated FAQ |
| DELETE | `/admin/auto-faqs/{id}` | Delete auto-generated FAQ |
| GET | `/admin/analytics/{school_id}/tokens` | Token usage stats (date range filter) |
| GET | `/admin/analytics/{school_id}/top-users` | Top N most active users |
| POST | `/debug/query` | Debug: shows raw chunks, role filtering, similarity scores |

---

## Multi-Tenancy Design

| Level | Isolation Method |
|-------|-----------------|
| School | `school_id` from JWT → separate LanceDB table, separate doc folder |
| Class/Section | `classes` field in chunks (e.g., `["10"]`, `["10-A"]`, `["all"]`) |
| Student | ERP API returns per-student allowed file list |
| Role | Always "parent" — single-role chatbot |

**Document folders:**
```
/opt/school-docs/         (Linux production)
D:\school-docs\           (Windows dev)
├── SCH001\     ← PLG1
├── SCH002\     ← PLG
└── SCH003\     ← SMHS
```

---

## Configuration (config.yaml)

| Setting | Value |
|---------|-------|
| API Port | 8000 |
| API Key (dev) | `rkbala` |
| Embedding Server | http://localhost:8080/embedding |
| LLM Server | http://localhost:11435/v1/chat/completions |
| Schools | SCH001 (PLG1), SCH002 (PLG), SCH003 (SMHS) |
| Chunk Size | 500 chars |
| Top K | 5 |
| Max Tokens | 2048 |
| Session TTL | 24 hours (configurable, 0 = never expire) |
| Temperature | 0.2 |
| JWT Algorithm | HS256 |
| ERP Base URL | "" (disabled — waiting for endpoint) |
| CORS Origins | chaloschools.in + localhost |
| FAQ Cache Threshold | 0.92 cosine similarity |
| FAQ Auto-Cache After | 3 hits |

---

## Production Deployment (Linux)

**Full guide:** `deploy/DEPLOYMENT_GUIDE.md`

Quick summary:
1. Upload to `/opt/rag-service/` on Ubuntu server
2. Create Python venv + install deps
3. Place models in `/opt/rag-service/models/`
4. Install systemd services (chatbot, llm-server, embedding-server)
5. Install Caddy (`apt install caddy`), copy Caddyfile to `/etc/caddy/`
6. Point DNS, enable firewall (ports 80/443/22 only)
7. Set up daily backup cron

---

## Key Decisions Made

1. **Tesseract OCR removed** — PyMuPDF text extraction only
2. **Gemma 4 E4B** replaces E2B — better instruction following
3. **format_answer()** post-processes LLM output — splits inline bullets
4. **normalize_text()** — fixes spaced-out OCR artifacts
5. **No source citation / follow-up questions** in chat UI
6. **Admin panel = single HTML file** — no React, no build step
7. **Widget = vanilla JS** — `<script>` tag embed, zero dependencies
8. **Caddy for HTTPS** — auto-SSL, runs on Linux as systemd service
9. **Branch filtering removed** from chunk filtering — unreliable from content
10. **FAQ cache is mission-critical** — reduces LLM load 60-80% at 500 concurrent users
11. **Role always "parent"** — single-role chatbot, no teacher/admin chat

### Decisions Made (Session 2 — 2026-06-13):
12. **Session TTL configurable** — default 24h, set 0 to never expire (config.yaml)
13. **Rescan is non-blocking** — runs in background thread, server stays responsive
14. **Auto-FAQs from documents** — LLM generates Q&A on ingestion, class-tagged, shown in sidebar
15. **No fake quick-action questions** — sidebar only shows questions from actual ingested docs
16. **Token tracking** — prompt + completion tokens logged per query for analytics
17. **Debug endpoint** — POST /debug/query shows raw retrieval pipeline for troubleshooting

---

## Open Questions / TBD

| # | Question | Status |
|---|----------|--------|
| 1 | ERP API endpoint for per-student document scoping | Waiting for endpoint format from ERP team |
| 2 | Admin panel auth — separate login or SSO with ERP? | Currently API key; TBD for production |
| 3 | Exact GGUF filename for Gemma 4 E4B | User has it downloaded but hasn't confirmed path |
| 4 | Scale: need queue/load-balancer for 500 concurrent? | FAQ cache may be enough; monitor first |
| 5 | SQLite → PostgreSQL migration trigger | When audit logs > 1M rows or multi-server |
