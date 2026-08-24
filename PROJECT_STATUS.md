# Project Status — Chalo Schools RAG Chatbot
## Last Updated: 2026-08-04

---

## Phase Overview

| Phase | Description | Status |
|-------|-------------|--------|
| Phase 0 | Core RAG pipeline (basic chat) | ✅ DONE |
| Phase 1 | Backend hardening (JWT, FAQ cache, rate limiting, security) | ✅ DONE |
| Phase 2 | Admin Panel UI (FAQs, analytics, branding, audit logs) | ✅ DONE |
| Phase 3 | Parent Chat UI (widget + full-page, JWT-aware) | ✅ DONE |
| Phase 4 | Production deployment (HTTPS, systemd, VAPT audit) | ✅ DONE |
| Phase 5 | Enhanced features (suggestions, email alerts, FAQ import/export) | ✅ DONE |
| Phase 6 | Feedback, analytics enhancements, UI redesign | ✅ DONE |
| Phase 7 | PRD gap analysis + rag_rules.txt quick wins | ✅ DONE (7/7 rules — #5/#7 built against an assumed ERP contract, not yet live-tested) |
| Phase 8 | Production-readiness pass: WSL migration, live verification, 2 bugs fixed | ✅ DONE — see below |
| Phase 9 | Dev-side hardening: greetings, stale dates, key separation, branch isolation, confidence threshold, injection scanning | ✅ DONE — see below |

---

## ✅ Phase 9: Dev-Side Hardening (2026-08-03/04)

Built from the Go-Live Readiness checklist — every item that didn't depend on the ERP team.

| Task | Status | Notes |
|------|--------|-------|
| Small-talk/greeting handling | ✅ DONE | `guardrails.py` `check_greeting()` — "hi"/"ok"/"thanks"/"bye" get a natural reply, skip search/AI entirely. Regex-anchored so real questions starting with those words still work normally. |
| Stale/expired date fix | ✅ DONE | `query.py`'s system prompt now includes today's actual date (rule 10) — AI can recognize a document's date has already passed. |
| Admin key separated from parent key | ✅ DONE | New `admin_api_key` config value; `require_admin()` checks it instead of the shared key. Live-verified: old key → 403 on admin routes, new key → 200. |
| Branch-level isolation | ✅ DONE (mechanism) | New `branch` field in the LanceDB schema + migration, tagged on ingestion, checked in `roles.py` alongside class. No real branch-tagged content exists yet — unit-verified only, same situation `student_ids` was in before ERP sync existed. |
| Confidence threshold enforcement | ✅ DONE | `retrieve()` now auto-falls-back to "I don't have an answer" when the top match is below `MIN_SIMILARITY`, instead of letting the AI attempt a weak-confidence answer. |
| Document injection scanning | ✅ DONE (flag-only) | `check_text_for_injection()` extracted from `check_input()`, reused at ingestion time in `ingest.py`. Logs a warning for admin review, doesn't block ingestion — avoids false-positiving a legitimate document. |
| API key removed from public frontend | ✅ DONE | `chat.html` / `chatbot-widget.js` — zero hardcoded keys left (confirmed via grep). Without a real JWT, both now refuse to run and show a "please use your parent portal login" message. |
| `generate_test_jwt.py` dev tool | ✅ DONE | Signs a real JWT with the project's actual `JWT_SECRET`; round-trip verified against `auth.py`'s real `decode_jwt()`. Replaces the old shared-key method for local frontend testing. |

**Port note:** app now runs on port 8001 (8000 is occupied by an unrelated Windows app, "Founder Jarvis", on this dev machine).

**config.yaml incident:** the file was briefly overwritten with unrelated Turso database credentials (accidental paste into the wrong file) — restored to the correct working configuration and re-verified against `config.py`. No project settings were lost.

---

## ✅ Phase 10: Automated Test Suite (2026-08-04)

First automated test suite for this project — 63 tests, all passing, covering everything that's been manually verified live throughout this project's testing.

| File | Covers |
|------|--------|
| `tests/test_guardrails.py` | Input validation, small-talk detection, repeat-question detection, document injection scanning |
| `tests/test_roles.py` | **The most safety-critical file** — category, class, student, and branch isolation, including the exact sibling-data-leak scenario this project spent significant effort fixing |
| `tests/test_query.py` | Confidence threshold enforcement, system prompt content (stale-date awareness, academic year rule) |
| `tests/test_faq_cache.py` | Class-scoped caching — the FAQ cache bug found while live-testing |

Run with: `python -m pytest -v` (works on Windows via `venv_new` — these are pure business-logic tests, `tests/conftest.py` stubs out the `lancedb` dependency so no live servers or WSL are needed to run them).

---

## ✅ Phase 8: Production-Readiness Handoff (2026-07-24)

**Goal:** get the project to a defensible "production-ready handoff" state, live-verified rather than unit-tested only.

| Task | Status | Notes |
|------|--------|-------|
| Move off blocked Windows environment | ✅ DONE | Full stack now runs in WSL2 Ubuntu-24.04, sidestepping Smart App Control entirely. `venv_linux` is the environment to use there. |
| Engine swap: llama-server.exe → llama-cpp-python | ✅ DONE | Installed via `pip install llama-cpp-python[server]` (PyPI, not a GitHub binary, per manager guidance). Serves OpenAI-style paths; `config.yaml`'s `embedding_url` updated to `/v1/embeddings` accordingly. |
| Confidence score bug | ✅ FIXED | Root cause: unnormalized embeddings from the new engine vs. normalized stored data. Fix: `ingest.py`'s `embed_texts()` now L2-normalizes everything. |
| FAQ cache class/student leak (write-time) | ✅ FIXED | `query.py`'s new `_is_safe_to_cache()` blocks caching any answer touching restricted category, class, or student-specific content. |
| Live isolation testing | ✅ DONE | School, class, and student isolation all proven via `/debug/query` + real `/chat` calls against live-inserted test data (since real data has no class/student-specific content yet). |
| Browser testing | ✅ DONE | Chat UI confirmed working live: real answers, intro message, repeat-question detection, word-limit rejection, two-tab class isolation via `?class=` URL param. |
| Suggestions engine bypassed privacy filter | ✅ FIXED | `suggestions.py` searched with an explicit "ignoring role filter" comment — a leftover from before per-student content existed. Now filters through `roles.filter_chunks_by_role()` like every other retrieval path. |
| FAQ cache had no class field at all (read-time) | ✅ FIXED | Deeper root cause than the write-time fix above: `CacheEntry`/`lookup()`/`record_question()` had zero concept of class, so a stale cached fallback for one class could get replayed to a different class. Added `class_context` to the cache's data model + SQLite schema (with a table-rebuild migration for the `UNIQUE` constraint), threaded through both `main.py` call sites. |
| Admin panel login | ✅ VERIFIED | `http://localhost:8000/static/admin/index.html` — select school, enter the rotated API key. |
| Secrets rotated | ✅ DONE (partial) | `api_key` fully replaced (random value, updated everywhere it's used). `jwt.secret` replaced with a random placeholder but **still needs the real value from whoever owns Chalo ERP's JWT signing** — can't be finalized unilaterally. |
| Handoff documentation | ✅ DONE | This section + the corresponding `SESSION_HANDOFF.md` entry + a published development-journal artifact covering the full multi-day history. |

**Not done, intentionally:** ERP circular/homework sync stays disabled (`erp.base_url` empty) — safe as-is, don't enable until the real contract (auth + response shape) is confirmed. The frontend's API-key-in-JavaScript pattern is a known architectural weakness (see Known Issues below), not something a key rotation actually fixes.

---

## ✅ Phase 0: Core RAG Pipeline (DONE)

| Task | Status | Notes |
|------|--------|-------|
| FastAPI server with /chat and /chat/stream | ✅ | Port 8000 |
| LanceDB vector storage (per-school tables) | ✅ | 768-dim embeddings |
| Document parsing (PDF, DOCX, XLSX, TXT) | ✅ | Tesseract removed |
| Folder watcher (watchdog + periodic scan) | ✅ | Real-time + every 5 min |
| Role-based chunk filtering | ✅ | parent/teacher/admin/super_admin |
| Session history (multi-turn chat) | ✅ | SQLite-backed |
| Audit logging | ✅ | All queries logged |
| Streaming SSE responses | ✅ | demo2.html works |
| LLM metadata extraction (classes, category) | ✅ | Auto-classifies docs |
| normalize_text() for OCR artifacts | ✅ | Fixes spaced chars |
| format_answer() post-processing | ✅ | Splits inline bullets |
| System prompt with formatting instructions | ✅ | Lists, bold, direct answer |
| Removed: source citation, follow-up Qs, confidence | ✅ | Cleaner UI |

---

## 🔲 Phase 1: Backend Hardening (NEXT)

| Task | Status | Notes |
|------|--------|-------|
| Swap to Gemma 4 E4B QAT model | ⏳ | Model downloaded, needs to be placed in models/ folder. Config already points to port 11435 (Ollama?) |
| Update config.yaml for E4B model filename | ⏳ | Depends on model filename confirmation |
| Update start.bat for E4B | 🔲 | |
| JWT authentication (validate from Chalo ERP) | ✅ DONE | app/auth.py — supports JWT (prod) + API key (dev fallback) |
| Per-ward document scoping (ERP API approach) | 🔲 | Will call ERP API for allowed files per student. Endpoint TBD. |
| FAQ cache layer | ✅ DONE | app/faq_cache.py — in-memory + SQLite, cosine similarity matching, auto-cache after 3 hits |
| Admin FAQ endpoints (CRUD) | ✅ DONE | app/admin.py — GET/POST/PUT/DELETE /admin/faq, cache clear |
| Rate limiting | ✅ DONE | app/security.py — 30 req/min chat, 60 req/min admin, per-IP sliding window |
| Security headers middleware | ✅ DONE | app/security.py — CSP, X-Frame-Options, HSTS, X-Content-Type-Options, etc. |
| Input sanitization hardening | ✅ EXISTS | app/guardrails.py — prompt injection detection, length limits, output sanitization |
| Admin analytics endpoints | ✅ DONE | app/admin.py — GET /admin/analytics/{school_id}, top questions |
| Admin audit log endpoints | ✅ DONE | app/admin.py — GET /admin/audit/{school_id} |
| Health check improvements | 🔲 | Include model info, cache stats |

---

## 🔲 Phase 2: Admin Panel UI

| Task | Status | Notes |
|------|--------|-------|
| Admin login page | ✅ DONE | API key login → validates against /admin/health |
| Dashboard (overview: docs count, queries today, top Qs) | ✅ DONE | Stats grid + quick overview |
| FAQ management (add/edit/delete seasonal Q&A) | ✅ DONE | Add/delete with categories, table view |
| Analytics view (top questions, unanswered, trends) | ✅ DONE | 30-day stats + top questions table |
| Settings (cache clear) | ✅ DONE | Clear auto-cache button |
| Audit log viewer | ✅ DONE | Table with timestamp, question, answer preview, confidence |
| Document list (read-only) | ✅ DONE | Shows ingested docs + rescan button |
| Force rescan button | ✅ DONE | Triggers /rescan endpoint |

---

## 🔲 Phase 3: Parent Chat UI

| Task | Status | Notes |
|------|--------|-------|
| Version 1: Floating widget (vanilla JS, `<script>` embed) | ✅ DONE | static/widget/chatbot-widget.js — configurable via data-attributes |
| Version 2: Full-page window (opens from ERP) | ✅ DONE | static/chat.html — sidebar + chat area |
| JWT-aware (reads token from ERP session) | ✅ DONE | Decodes JWT for student name, class, section |
| Student details display (name, class, section, branch) | ✅ DONE | Sidebar card shows decoded JWT claims |
| School branding (configurable color) | ✅ DONE | data-color attribute on widget, CSS variable on full page |
| Personalized welcome message | ✅ DONE | "Hi! Welcome back" + student name if available |
| Quick action questions | ✅ DONE | School timings, fees, holidays, exams, transport |
| Mobile responsive | ✅ DONE | Widget goes full-screen, sidebar hides on mobile |

---

## ✅ Phase 4: Production Deployment

| Task | Status | Notes |
|------|--------|-------|
| HTTPS via Caddy (auto-SSL) | ✅ DONE | deploy/Caddyfile — auto Let's Encrypt |
| Systemd services (auto-restart) | ✅ DONE | chatbot.service, llm-server.service, embedding-server.service |
| Backup automation (SQLite + LanceDB) | ✅ DONE | deploy/backup.sh — daily cron, 30-day retention |
| VAPT security checklist | ✅ DONE | In DEPLOYMENT_GUIDE.md — 10 items checked |
| Deployment guide | ✅ DONE | deploy/DEPLOYMENT_GUIDE.md — 12-step guide |
| Firewall config | ✅ DONE | UFW rules in guide — only 80/443/22 exposed |

---

## ✅ Phase 5: Enhanced Features (Post-MVP)

| Task | Status | Notes |
|------|--------|-------|
| Question suggestions on fallback | ✅ DONE | app/suggestions.py — LLM generates 3 related answerable questions |
| "Did you mean?" UI in chat | ✅ DONE | Clickable suggestion buttons in widget + full-page chat |
| Unanswered questions email alert | ✅ DONE | app/email_alerts.py — SMTP, background thread, HTML template |
| Email settings in Admin Panel | ✅ DONE | Settings page: SMTP host/port/user/pass, recipients |
| FAQ Excel export | ✅ DONE | GET /admin/faq/{school_id}/export → downloads .xlsx |
| FAQ Excel import | ✅ DONE | POST /admin/faq/{school_id}/import — uploads .xlsx, bulk creates |
| FAQ edit (update) | ✅ EXISTS | PUT /admin/faq/{id} endpoint already existed |
| Email config in config.yaml | ✅ DONE | email_alerts section with SMTP details |
| Backup before changes | ✅ DONE | backup_20260613_2058.zip |
| Session TTL configurable | ✅ DONE | config.yaml: session_ttl_hours (default 24, 0=never) |
| Session persistence (localStorage) | ✅ DONE | Chat survives page reloads |
| Session expiry notice in chat | ✅ DONE | Parents see "history kept for X hours" message |
| Disaster Recovery plan | ✅ DONE | deploy/DISASTER_RECOVERY.md |
| Health monitoring script | ✅ DONE | deploy/monitor.sh — cron every 5 min, email alerts |

---

## ✅ Phase 5b: Auto-Generated FAQs (Dynamic, Class-Filtered)

| Task | Status | Notes |
|------|--------|-------|
| Auto FAQ generation from documents | ✅ DONE | app/faq_generator.py — LLM generates 3-5 Q&A per doc on ingestion |
| Class-filtered FAQ serving | ✅ DONE | GET /chat/suggested-questions?school_id=X&student_class=Y |
| Dynamic quick questions in chat UI | ✅ DONE | Sidebar loads FAQs from API, filtered by parent's class |
| Fallback to generic questions | ✅ DONE | If no auto-FAQs exist yet, shows generic timings/fees/holidays |
| FAQ deletion on re-ingestion | ✅ DONE | Old FAQs removed when document is re-ingested |

---

## ✅ Phase 5c: Analytics, Performance & Debugging

| Task | Status | Notes |
|------|--------|-------|
| Token usage tracking | ✅ DONE | prompt_tokens + completion_tokens stored per query in audit_log |
| Token usage in Admin Panel | ✅ DONE | Analytics page shows total tokens (prompt + completion) |
| Top 5 active users | ✅ DONE | Admin Analytics shows session_id, query count, tokens used |
| Token stats API (date range) | ✅ DONE | GET /admin/analytics/{school_id}/tokens?since=&until= |
| Top users API | ✅ DONE | GET /admin/analytics/{school_id}/top-users?limit=5&days=30 |
| DB migration (safe) | ✅ DONE | ALTER TABLE adds columns on startup if missing |
| Non-blocking rescan | ✅ DONE | Rescan + FAQ gen runs in background thread, doesn't block server |
| Non-blocking FAQ generation | ✅ DONE | /generate-faqs endpoint returns immediately |
| Debug query endpoint | ✅ DONE | POST /debug/query — shows raw chunks, role filtering, similarity |
| FAQ edit in admin panel | ✅ DONE | Edit button on FAQ table, modal pre-fills existing data |
| Auto-FAQs in admin panel | ✅ DONE | Separate section showing LLM-generated FAQs with edit/delete |
| Remove misleading fallback Qs | ✅ DONE | Chat sidebar only shows questions from actual documents |
| Subfolder file search fix | ✅ DONE | FAQ generator uses rglob to find files in subfolders |

---

## Confirmed Requirements (from manager discussion, 2026-07-24)

### Multi-child sibling isolation — acceptance criteria

A parent with two children (e.g. one in Class 5, one in Class 7) must get **strictly separate views per child**, confirmed as follows:

1. While logged in as/viewing the Class 7 child, the parent sees Class 7's circulars, homework, everything relevant to that child.
2. Switching to the Class 5 child (re-login is explicitly acceptable — no in-session switcher required for now) shows **only** Class 5 data. Class 7 content must never appear in the Class 5 view, and vice versa.
3. Within a single class, **common classwork/homework** (given to the whole class) must be visible to every parent in that class, but **individual/private work** (e.g. a teacher assigns one roll number a separate project) must be visible **only** to that one student's parent — not the rest of the class, not a sibling in a different class.

**Status: satisfied by existing implementation.**
- Point 1 & 2 (class isolation, re-login-based child switching) — handled by the existing JWT model (`auth.py` `TokenClaims`, one child per token) + `roles.py` class filtering. No new work needed unless an in-session child switcher is wanted later (see `PRD_GAP_ANALYSIS.md`'s multi-child JWT gap — the PRD's `selected_student_id` Chat API field would be the way to build that, not built yet).
- Point 3 (common vs. private homework) — handled by the `student_ids` field added to the LanceDB schema this session (`["all"]` = common, `["STU...]` = private) + the student-level filter in `roles.py`. Unit-verified with a Rahul/Priya-style test case; not yet exercised with real homework data since ERP homework sync is still pending the real API contract (see `erp_sync.py`).

**Live verification (2026-07-24, WSL):** re-tested with real inserted data (`insert_isolation_test.py` / `cleanup_isolation_test.py`) through the actual running API, not just unit tests:
- `/debug/query` confirmed the real retrieval + `roles.py` filter correctly includes only the requesting parent's own class, and excludes another student's private content, in the same single test.
- `/chat` confirmed the same live, end-to-end, for both a Class 5 and a Class 8 parent asking the identical question — each got only their own class's answer.
- **Found and fixed a real bug in the process**: the FAQ cache (`faq_cache.py`) has no per-class or per-student scoping — it replays a cached answer to *any* parent asking a similar-enough question, regardless of whether they're allowed to see the underlying content. A class-5-specific answer briefly leaked to a request with no class set this way. Fixed by adding `query.py`'s `_is_safe_to_cache()` — an answer is now only ever written to the FAQ cache if every chunk it was built from is tagged `classes: ["all"]` **and** `student_ids: ["all"]` **and** isn't `admin_only`/`teacher_only`. Restricted or class/student-specific answers are still generated correctly, they just aren't cached for reuse by other parents.

---

## Known Issues / Tech Debt

| Issue | Priority | Notes |
|-------|----------|-------|
| Formatting sometimes still single-line | HIGH | Swapping to E4B should fix |
| Spaced-out chars from source PDFs | MEDIUM | normalize_text() handles most; E4B helps |
| No JWT auth yet (using API key) | HIGH | Phase 1 priority |
| No rate limiting | HIGH | Phase 1 |
| No FAQ cache | MEDIUM | Phase 1 |
| ~~Branch-level filtering not implemented~~ | ~~MEDIUM~~ | **FIXED 2026-08-04** — see Phase 9. Mechanism built, unit-verified; no real branch-tagged data exists yet to test live against. |
| Demo HTML has hardcoded school options | LOW | Will be replaced by proper UI |
| ~~Sibling/classmate data isolation is broken~~ | ~~HIGH~~ | **FIXED 2026-07-23** — `roles.py` now filters on `student_ids` too, not just `class`. See rag_rules.txt #7 in Phase 7 below. |
| ERP circular sync needs a rewrite against the real contract (partially known now) | MEDIUM | Real endpoint confirmed 2026-07-24: `POST https://chaloschools.in/plgsvc/PortalManagement/ParentPortalService.asmx/PortalStudentCircularList`, body `{"request": "<JSON-encoded string>"}` containing `StudentID, ClassID, SectionID, DbPrefix, AcademicYearID, BranchID, CategoryID, FromDate, ToDate, ...`. **Key finding: this is per-student, not per-school** — `erp_sync.py`'s current design (bulk-fetch all circulars for a school) doesn't match; needs restructuring around a student list, or converting to on-demand per-chat-request fetching like the unused `erp_client.get_allowed_documents` pattern. Also still missing: the auth headers and the response shape (not yet retrieved). Homework endpoint contract still fully unconfirmed. |
| ~~LanceDB schema migration (`add_columns`) not yet run against real data~~ | ~~MEDIUM~~ | **VERIFIED 2026-07-24** — ran clean against the real on-disk tables (938 chunks) inside WSL Ubuntu. `/chat` returned a correct, sourced answer on the first live end-to-end test. |
| Academic-year scoping is prompt-only, not enforced | LOW | `CURRENT_ACADEMIC_YEAR` (config.yaml) is passed to the LLM as an instruction (query.py `build_system_prompt`), but there's no `academic_year` field on documents to hard-filter by — relies on the LLM honoring the instruction. |
| ~~Dev machine can't run llama-server/LanceDB~~ | ~~LOW (env-specific)~~ | **RESOLVED 2026-07-24** — set up WSL2 Ubuntu-24.04 (Smart App Control doesn't apply inside the Linux VM). Engine installed via `pip install llama-cpp-python[server]` (PyPI, not a raw GitHub binary — per manager's guidance) instead of `llama-server.exe`. Full stack (embedding server, chat server, FastAPI app, real LanceDB data) confirmed live. Note: `config.yaml`'s `embedding_url` changed from `/embedding` to `/v1/embeddings` — that's the OpenAI-style path `llama-cpp-python`'s server uses, vs. `llama-server.exe`'s own path. |
| ~~Confidence score returns near-zero (`~1.6e-6`) on live queries~~ | ~~MEDIUM~~ | **FIXED 2026-07-24** — root cause confirmed via `debug_confidence.py`: fresh query embeddings from `llama-cpp-python` were unnormalized (length ~785), stored chunks were normalized (length 1.0). Fixed by L2-normalizing every embedding in `ingest.py`'s `embed_texts()`. Verified live: confidence now returns sane values (e.g. `0.49`). |
| ~~FAQ cache had no class/student scoping~~ | ~~HIGH~~ | **FIXED 2026-07-24** — found while live-testing isolation (see Confirmed Requirements section above). `query.py`'s `_is_safe_to_cache()` now blocks caching any answer built from class-specific, student-specific, or restricted-category content. |
| ~~API key exposed in public frontend JavaScript~~ | ~~HIGH~~ | **FIXED 2026-08-04** — see Phase 9. Key fully removed from `chat.html`/`chatbot-widget.js` (zero matches on grep); both now require a real JWT and refuse to run without one. Admin key also separated from the parent key the same round, closing the "leaked chat key = leaked admin key" risk too. |
| Confidence threshold computed but not enforced | (superseded) | See Phase 9 — now enforced. |
| LanceDB delete-by-filename uses raw string interpolation | MEDIUM | `table.delete(f"source = '{filename}'")` in `ingest.py`/`erp_sync.py` — values come from trusted sources (school staff filenames, ERP IDs) today, but this is bad practice and should be fixed properly (parameterized/escaped) before wider exposure. Not part of the Phase 9 batch. |
| ~~"Did you mean?" suggestions bypassed the privacy filter~~ | ~~HIGH~~ | **FIXED 2026-07-24** — `suggestions.py` had an explicit `# ignoring role filter` bypass from before per-student content existed. Now filters through `roles.filter_chunks_by_role()`. |
| ~~FAQ cache had no class scoping (read-time)~~ | ~~HIGH~~ | **FIXED 2026-07-24** — added `class_context` to `CacheEntry`/`lookup()`/`record_question()` + a SQLite constraint migration, so an answer cached for one class can never be replayed to a different class. Deeper fix than the earlier write-time-only `_is_safe_to_cache()` check. |

---

## Questions to Resolve

1. ~~How do documents get their branch tag?~~ → Via folder structure OR LLM classification at ingest time
2. What JWT claims does Chalo ERP provide? (Need: school_id, role, class, section, branch, student_name)
3. Admin panel: standalone app or part of Chalo ERP?
4. What domain will the chatbot be deployed to?
5. How many concurrent users expected per school?
6. **Confirm the real ERP circulars/homework endpoint shape** — `app/erp_sync.py` (2026-07-23) was built against an assumed contract (see its docstring); needs the real field names/response format to swap in.
---

## ✅ Phase 6: Feedback, Analytics & UI Redesign (2026-06-14)

| Task | Status | Notes |
|------|--------|-------|
| RAG chunk_size 500→1000, overlap 50→100, top_k 5→8 | ✅ DONE | config.yaml — improves retrieval for factual queries |
| Embedding server batch size 512→2048 | ✅ DONE | start.bat — fixes "input too large" error for 1000-char chunks |
| Force rescan (re-ingest unchanged files) | ✅ DONE | ingest.py + watcher.py — `force=True` parameter |
| FAQ delete bug ("FAQ 0 not found") | ✅ FIXED | faq_cache.py — store `_db_id` on entries |
| Admin panel login broken (JS syntax error) | ✅ FIXED | index.html — removed hanging /health fetch, fixed template literal |
| Auto-FAQ edit modal (popup with all fields) | ✅ DONE | index.html — question, answer, category, classes, expires_at |
| Auto-expiry for time-sensitive FAQs | ✅ DONE | faq_generator.py — LLM auto-sets `expires_on`, expired FAQs hidden from parents |
| Capture all Q&A (AUTO_CACHE_MIN_HITS=1) | ✅ DONE | faq_cache.py — every successful Q&A persisted immediately |
| Parent feedback 👍👎 | ✅ DONE | POST /chat/feedback, feedback table, buttons in chat + widget, admin Feedback page |
| Enhanced analytics (trends, peak hours, satisfaction) | ✅ DONE | /trends, /peak-hours, /satisfaction endpoints + admin charts |
| Parent Chat UI redesign (modern) | ✅ DONE | chat.html — WhatsApp/iMessage style, gradient avatars, hover feedback |
| Widget UI redesign (modern) | ✅ DONE | chatbot-widget.js — Intercom/Drift style, pulse bubble, slide-up window |
| FAQ generation debug logging | ✅ DONE | faq_generator.py — prints raw LLM response for debugging |
| FAQ prompt improvements (softer Rule 7) | ✅ DONE | Still generates policy FAQs even if doc has past dates |

---

## 🔲 Phase 7: PRD Gap Analysis + rag_rules.txt Quick Wins (2026-07-23)

| Task | Status | Notes |
|------|--------|-------|
| PRD/FRD gap analysis vs. current codebase | ✅ DONE | `PRD_GAP_ANALYSIS.md` — FR-by-FR comparison, phased roadmap estimate (8–13 wks to close the gap) |
| rag_rules.txt #1: No repeat questions | ✅ DONE | `guardrails.check_repeat_question()`, wired into `/chat` + `/chat/stream` in `main.py` |
| rag_rules.txt #2: Chat history limit | ✅ ALREADY DONE | `MAX_HISTORY` in config.yaml (pre-existing) |
| rag_rules.txt #3: Chat word limit | ✅ DONE | `MAX_INPUT_WORDS` (config.yaml, default 100), enforced in `guardrails.check_input()` |
| rag_rules.txt #4: Do's/Don'ts intro + academic year | ✅ DONE (soft) | `query.build_intro_message()` + new `ChatResponse.intro` field / SSE `"intro"` event; academic-year rule added to system prompt — prompt-level only, not hard-filtered |
| rag_rules.txt #5: Homework/circular/event/holiday/exam coverage | ✅ DONE (assumed contract) | `app/erp_sync.py` — pulls circulars/homework from ERP, indexes into the same per-school LanceDB table as documents. Real ERP request/response shape still TBD; parsing is isolated to 2 functions for an easy swap. Not yet live-tested (see below). |
| rag_rules.txt #6: "Contact School" fallback | ✅ ALREADY DONE | `fallback_message` per school in config.yaml (pre-existing) |
| rag_rules.txt #7: Block sibling data | ✅ DONE | `roles.py` now filters on `student_ids` (new LanceDB field) in addition to `class` — unit-verified that a parent without a matching `student_id` never sees another student's homework chunk, even in the same class |

### Phase 7b: ERP Circular/Homework Sync + Student Scoping (2026-07-23, part 2)

| Task | Status | Notes |
|------|--------|-------|
| LanceDB schema: `source_type` + `student_ids` fields | ✅ DONE | `ingest.py` `SCHEMA`; `_ensure_schema()` backfills existing tables via `table.add_columns()` (lancedb 0.34) — **not yet run against real on-disk tables, verify first** |
| ERP circular/homework fetch + sync | ✅ DONE (assumed contract) | `app/erp_sync.py` — `fetch_circulars`/`fetch_homework` + `sync_circulars`/`sync_homework`, fail-open on ERP errors like `erp_client.py` |
| Periodic ERP sync | ✅ DONE | `watcher.py`'s periodic loop, own cadence via `erp.sync_interval_minutes` (default 10), independent of the folder-scan interval |
| Manual ERP sync trigger | ✅ DONE | `POST /sync-erp/{school_id}` — mirrors `/rescan/{school_id}`, background thread |
| Student-level chunk filtering | ✅ DONE | `roles.py` — see rag_rules #7 row above |

