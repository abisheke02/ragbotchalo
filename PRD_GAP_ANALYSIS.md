# Gap Analysis: Current Codebase vs. Parent Chatbot PRD/FRD (v1.1, 2026-07-21)

Scope: maps every functional requirement in `pdf.pdf` (Parent Chatbot for School ERP) and every rule in `rag rules.txt` against what actually exists in `d:\1\rag-service` today. Status legend: ✅ Done · ⚠️ Partial · ❌ Missing.

---

## 1. Architecture-level gap

The PRD assumes an **ERP-integrated, multi-parent, multi-child system** with live circular/homework sync and a `tenant → school → branch → class → section → student` hierarchy, backed by PostgreSQL+pgvector or OpenSearch/Qdrant.

The current codebase is a **standalone local prototype**: static document folders per school, LanceDB per-school tables, no ERP connection, no student-level identity — only a flat `class`/`section` string passed in on each request. This is the single biggest gap and almost every FR below traces back to it.

| PRD concept | Current equivalent | Gap |
|---|---|---|
| `tenant_id` | Not present at all | System is single-tenant-per-deployment; schools are the top level, no tenant layer above them |
| `parent_id` (verified identity) | JWT claims (`student_id`, `student_class`, `section`, `branch`) in [auth.py](app/auth.py) | No parent-to-multiple-children resolution; JWT carries one child's context only |
| `student_id` scoping | Not present in LanceDB schema ([ingest.py:23-33](app/ingest.py#L23-L33)) | Documents/chunks only carry `classes` (list) and `category` — no `student_ids` field, so sibling isolation is impossible at the data layer |
| ERP circular/homework sync | Not present | Only static file ingestion via folder watcher ([watcher.py](app/watcher.py)); no `POST /v1/ingestion/circulars` or `/homework` equivalent |
| Vector store | LanceDB (embedded, per-school table) | PRD recommends PostgreSQL+pgvector for MVP or OpenSearch/Qdrant for scale — LanceDB is a valid but unlisted alternative; fine to keep, just note it deviates from §10 |
| Hybrid search (vector + keyword) | Vector-only (`table.search(embedding)` in [ingest.py](app/ingest.py) / [query.py:79-83](app/query.py#L79-L83)) | FR-RET-01 (hybrid search) not implemented |

---

## 2. FR-by-FR status

### 4.1 Authentication and Session (FR-AUTH-01..04)
- FR-AUTH-01 (Parent auth via existing mechanism) — ✅ JWT verified in [auth.py](app/auth.py), with `X-API-Key` dev fallback in [main.py:67-78](app/main.py#L67-L78)
- FR-AUTH-02 (Identity token on every request) — ✅ same
- FR-AUTH-03 (Session context) — ✅ SQLite session history, [db.py:157-190](app/db.py#L157-L190)
- FR-AUTH-04 (Multi-child context) — ❌ JWT claims model assumes one child per token; no child-switcher

### 4.2 Access Control (FR-ACL-01..09)
- FR-ACL-01 Tenant isolation — ❌ no tenant concept
- FR-ACL-02 School isolation — ✅ separate LanceDB table per school ([ingest.py:36-42](app/ingest.py#L36-L42))
- FR-ACL-03 Branch-level access — ⚠️ JWT carries `branch` but nothing filters retrieval by it ([roles.py](app/roles.py) only checks `class`)
- FR-ACL-04 Class/section access — ⚠️ class is checked ([roles.py:45-49](app/roles.py#L45-L49)); section is not
- FR-ACL-05 Student-level access (raised to Must in PRD) — ❌ no `student_ids` on chunks; **this is the rule that would fix "sibling data" leakage from rag_rules.txt item 7**
- FR-ACL-06 Access scope resolver from ERP — ❌ no ERP call; metadata comes only from the request body/JWT
- FR-ACL-07 Retrieval filtering by resolved scope — ⚠️ filtering exists but only on class/category, not full scope
- FR-ACL-08 Default policy for missing audience metadata — ⚠️ defaults to `["all"]`/`"general"` ([ingest.py:161-167](app/ingest.py#L161-L167)) which is more permissive than the PRD's recommended "hide or require review"
- FR-ACL-09 Unauthorized access handling (don't reveal restricted content) — ✅ filtered chunks never reach the LLM ([query.py:90-94](app/query.py#L90-L94))

### 4.3–4.4 Ingestion & Processing (FR-ING-01..10, FR-DOC-01..06)
- Folder-based ingestion, auto-detect new files, incremental via hash — ✅ all present ([watcher.py](app/watcher.py), [ingest.py:172-249](app/ingest.py#L172-L249))
- Supported types: PDF/DOCX/XLSX/images/TXT/MD — ✅ (PRD also lists PPTX/CSV — ❌ not supported by [parsers.py](app/parsers.py))
- OCR — ✅ Tesseract, per README
- Metadata extraction (tenant/school/branch/title/dates/etc.) — ⚠️ only `classes` + `category` extracted via LLM ([ingest.py:119-167](app/ingest.py#L119-L167)); no branch_id, no structured dates
- Audience classification — ⚠️ class-list only, no branch/section/student granularity
- Reindexing on update / delete handling / failure logging — ✅ [ingest.py:223-231](app/ingest.py#L223-L231), [watcher.py:157-161](app/watcher.py#L157-L161)
- Chunking 300–800 tokens w/ overlap — ✅ conceptually (1000 chars/100 overlap, char-based not token-based — close enough for MVP)

### 4.5–4.6 Circular & Homework Sync (FR-CIRC-*, FR-HW-*)
- ❌ Entirely missing. No ERP API client for circulars/homework exists (only [erp_client.py](app/erp_client.py), which per its scope is for per-ward document filtering, not circular/homework retrieval — worth confirming its exact current use).

### 4.7 Search & Retrieval (FR-RET-01..07)
- FR-RET-01 Hybrid search — ❌ vector-only
- FR-RET-02 Metadata filtering (tenant/school/branch/class/section/student) — ⚠️ class/category only
- FR-RET-03 Source type filtering (doc/circular/homework) — ❌ only one source type exists (documents)
- FR-RET-04 Recency boost — ❌ not implemented
- FR-RET-05 Reranking — ❌ not implemented
- FR-RET-06 Top-K retrieval — ✅ `TOP_K=8` in config, fetched at 2x then filtered ([query.py:81](app/query.py#L81))
- FR-RET-07 No-answer handling — ✅ fallback message when no chunks found ([query.py:158-166](app/query.py#L158-L166))

### 4.8 Answer Generation (FR-GEN-01..07)
- Grounded generation, no speculation, citations, concise, date awareness — ✅ all covered by the system prompt in [query.py:35-64](app/query.py#L35-L64)
- Clarification questions — ❌ not implemented (LLM never asks follow-ups back)
- Language support — ✅ "respond in the same language" instruction exists

### 4.9 ERP Tool Invocation (FR-TOOL-01..04)
- ❌ Entirely missing — no live circular/homework API calls, no tool-routing logic. Everything is retrieval-only against pre-ingested static documents.

### 4.10 Admin & Moderation (FR-ADM-01..05)
- ✅ Mostly covered — [admin.py](app/admin.py) has source management, document list, rescan, ingestion status. Confirm "review unclassified documents" workflow specifically — currently unclassified docs default to `all`/`general` rather than entering a review queue.

### 4.11 Audit, Analytics, Feedback (FR-AUD-01..04)
- ✅ Strong coverage — [db.py:195-298](app/db.py#L195-L298) logs queries, tokens, top users, feedback with satisfaction %.

### 4.12 Data Retention (FR-DATA-01..03)
- ✅ Content deletion on file removal ([ingest.py:252-259](app/ingest.py#L252-L259)); session TTL configurable ([config.yaml](config.yaml) `session_ttl_hours`)
- ⚠️ No explicit "right to erasure" endpoint for a specific parent's chat history on demand

---

## 3. `rag rules.txt` items mapped to the same codebase

| # | Rule | Status | Where it would live |
|---|---|---|---|
| 1 | No repeat questions | ❌ Missing | New check in [main.py chat_endpoint](app/main.py#L120) before calling `chat()` — compare against last N questions in `db.get_session_history` |
| 2 | Chat history limit | ✅ Done | `MAX_HISTORY` in [config.yaml](config.yaml) |
| 3 | Chat word limit | ⚠️ Partial | [guardrails.py:33](app/guardrails.py#L33) is char-based; needs a word-count variant, and no cap currently exists on the *answer* length beyond `MAX_TOKENS` |
| 4 | Do's/Don'ts intro + academic-year scoping | ❌ Missing | Needs a new onboarding response (likely surfaced once per session via `/chat/session-info`) plus an `academic_year` field added to document metadata and system prompt |
| 5 | Homework/circular/rulebook/event/holiday/exam | ❌ Missing (documents/circulars only) | Depends entirely on the ERP sync gap above (FR-CIRC/FR-HW) |
| 6 | "Contact School" fallback | ✅ Done | `fallback_message` in [config.yaml](config.yaml) |
| 7 | Block sibling data | ❌ Missing (data model gap) | Needs `student_ids` on chunks + JWT to carry the full list of a parent's linked students (FR-ACL-05) |

---

## 4. Recommended phased roadmap (adapted from PRD §12)

Because a meaningful chunk of the PRD is already built, several PRD phases can be **compressed or skipped** rather than done from scratch:

| PRD Phase | PRD estimate | Adjusted for this codebase | Why |
|---|---|---|---|
| Phase 0: Discovery & Design | 1–2 wks | 1 wk | Architecture mostly known; mainly need to confirm ERP data model for circulars/homework/student mapping |
| Phase 1: Core Infrastructure | 1–2 wks | Skip/trivial | Already running (FastAPI + LanceDB + SQLite); only needed if migrating off LanceDB |
| Phase 2: Parent Access Resolver | 1–2 wks | 1–2 wks | Biggest real gap — need ERP call for parent→student(s) mapping, replacing the current single-child JWT assumption |
| Phase 3: Document Ingestion | 2–3 wks | Skip/trivial | Already solid; just extend metadata schema with `student_ids`/`branch_id`/`academic_year` |
| Phase 4: Circular & Homework Sync | 1–2 wks | 2–3 wks | Net-new — no ERP API client for this exists yet |
| Phase 5: Retrieval Service | 2–3 wks | 1–2 wks | Metadata filtering needs extending to branch/section/student; hybrid search + reranking are the two net-new pieces |
| Phase 6: LLM Orchestration & Chat API | 2 wks | 3–5 days | Mostly done; add rag_rules.txt items 1/3/4 here |
| Phase 7: ERP Tool Integration | 1–2 wks | 1–2 wks | Net-new |
| Phase 8: Admin Controls | 1–2 wks | 3–5 days | Mostly done; add unclassified-document review queue |
| Phase 9: Testing & QA | 2 wks | 2 wks | Unchanged — the PRD's golden-test-set / permission-isolation tests (§13) are exactly what would catch the sibling-leakage bug |
| Phase 10–11: Pilot & Production Rollout | 3–6 wks | 3–6 wks | Unchanged |

**Net estimate:** roughly **8–13 weeks** instead of the PRD's 18–28, since ingestion, admin, auth, and audit are already largely in place — the real work is the ERP integration layer (parent/student resolution + circular/homework sync) and tightening the permission model down to student level.

---

## 5. Highest-priority fixes (do these regardless of full-PRD timeline)

1. **FR-ACL-05 / rag_rules #7 (sibling leakage)** — this is flagged "High impact" in the PRD's own risk table (§14) and is currently a real gap: two parents with children in the *same class* can see each other's class-scoped content, and there's no student-level field to prevent it even in principle.
2. **FR-ACL-08 default policy** — current default (unclassified → visible to all) is the *opposite* of the PRD's recommended default (unclassified → hidden pending review). Worth revisiting given #1.
3. **rag_rules #1 (repeat questions)** and **#4 (Do's/Don'ts + academic year)** are small, self-contained additions that don't depend on the ERP integration and could ship immediately.
