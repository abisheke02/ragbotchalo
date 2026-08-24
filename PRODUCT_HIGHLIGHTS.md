# Chalo Schools RAG Chatbot — Product Highlights

> **A fully local, AI-powered school document chatbot built for the Chalo Schools ERP ecosystem.**

---

## 🎯 What Makes This Special

### 1. Zero Cloud Dependency — Fully Local AI

Unlike ChatGPT, Gemini, or any cloud-based chatbot, this system runs **entirely on your own server**. No data ever leaves your premises.

| Feature | Cloud Chatbots | Our Chatbot |
| --- | --- | --- |
| Data privacy | ❌ Data sent to third-party servers | ✅ Everything on your hardware |
| Monthly cost | 💸 $500-5000/month (API calls) | ✅ One-time server cost |
| Internet required | ❌ Yes — goes down if internet fails | ✅ Works offline (local network) |
| VAPT compliance | ⚠️ Difficult to audit | ✅ Full control, auditable |
| Speed | 🐢 Network latency + queue | ⚡ Direct local inference |

---

### 2. Parents Get Instant, Personalized Answers

- **Class-filtered:** A Class 5 parent only sees Class 5 circulars, fee structures, and homework — never Class 10 content
- **FAQ cache:** Frequently asked questions are answered **instantly** (0.1s) without touching the AI model — 60-80% of queries are cache hits
- **Smart suggestions:** If a parent phrases a question awkwardly, the chatbot suggests related questions it *can* answer ("Did you mean...?")
- **Multi-language:** Responds in the same language the parent asks in (Hindi, Telugu, English, etc.)

---

### 3. Self-Maintaining — Documents Auto-Ingest

Schools don't need to do anything extra. When a circular, homework sheet, or notice is uploaded to the ERP:

1. File automatically appears in the watched folder
2. System detects it within seconds (real-time watcher)
3. Text is extracted, chunked, and indexed
4. **FAQ pairs are auto-generated** from the content
5. Parents can immediately ask questions about it

**No manual tagging, no configuration, no training required.**

---

### 4. Admin Panel — Non-Technical Friendly

The school admin (who has zero tech background) can:

| Action | How |
| --- | --- |
| See what parents are asking | Dashboard → Top Questions |
| Add instant answers for seasonal queries | FAQs → Add FAQ |
| Bulk-add FAQs from Excel | FAQs → Import Excel |
| See unanswered questions | Audit Log (filtered by confidence) |
| Get email alerts for questions chatbot can't answer | Settings → Email Alerts |
| Force re-process documents | Documents → Rescan |

All from a simple web UI — no terminal, no code, no configuration files.

---

### 5. Multi-Tenant by Design (200 Schools, Isolated)

| Aspect | Implementation |
| --- | --- |
| Data isolation | Each school has its own vector database table |
| Auth | JWT from Chalo ERP — school_id is **never** user-supplied |
| Branding | Per-school colors and messaging |
| FAQ management | Per-school admin panel |
| Document folders | Separate watched folder per school |
| Scaling | Independent — one school's load doesn't affect others |

**School A can never see School B's documents, questions, or analytics.**

---

### 6. Production-Grade Security (VAPT Ready)

| Security Layer | Implementation |
| --- | --- |
| Authentication | JWT HS256 from Chalo ERP (validated on every request) |
| Rate limiting | 30 requests/min per IP (prevents abuse/DDoS) |
| Input sanitization | Prompt injection detection + length limits |
| Security headers | CSP, HSTS, X-Frame-Options, X-Content-Type-Options |
| HTTPS | Auto-SSL via Caddy (Let's Encrypt) |
| Port security | Only 80/443 exposed; internal services on localhost only |
| Audit trail | Every question + answer logged with timestamp and session |
| CORS whitelist | Only chaloschools.in domains allowed |

---

### 7. Smart Cost Efficiency at Scale

For 500 concurrent users across 200 schools:

| Strategy | Savings |
| --- | --- |
| FAQ cache (cosine similarity matching) | 60-80% of queries never hit the LLM |
| Auto-generated FAQ from documents | New content = instant FAQ cache, further reducing LLM calls |
| Local model (no API fees) | $0/month for AI, regardless of usage volume |
| Embedding-based search | Only relevant chunks sent to LLM (not entire documents) |
| Per-student document scoping | Smaller search space = faster + cheaper |

**Net effect:** A $500/month cloud chatbot bill becomes $0/month running cost after initial hardware investment.

---

### 8. Disaster-Proof

| Protection | Details |
| --- | --- |
| Auto-restart on crash | systemd services with `Restart=always` |
| Daily backups | SQLite + vector DB backed up daily, 30-day retention |
| Health monitoring | Every 5 minutes, email alert if any service goes down |
| Recovery time | < 2 hours from total server failure |
| Data loss window | < 24 hours (daily backup) |
| Document re-buildable | Vector index can be rebuilt from source documents |

---

### 9. Embeddable Anywhere

Two deployment modes for maximum flexibility:

**Option A: Floating Widget (1 line of code)**

```html
<script src="https://rag.chaloschools.in/static/widget/chatbot-widget.js"
  data-school-id="SCH001" data-jwt="..."></script>

```

Drop this into any page — Chalo ERP, school website, parent app — and the chatbot bubble appears.

**Option B: Full-Page Chat** Standalone page with student info sidebar, personalized welcome, and quick-action buttons. Opens in a new window from the ERP.

Both are mobile-responsive, work on any device, and require zero installation for parents.

---

### 10. Transparent & Auditable

- **Every question logged** — admins can see exactly what parents are asking
- **Confidence scores** — know how sure the chatbot is about each answer
- **Source tracking** — see which document each answer came from
- **Unanswered question alerts** — email notification when the chatbot can't help
- **No hallucination** — if the answer isn't in the documents, it says so clearly ("I do not have an answer. Please contact the school.")

---

## 📊 Key Metrics

| Metric | Value |
| --- | --- |
| Average response time (FAQ cache hit) | < 0.5 seconds |
| Average response time (RAG pipeline) | 15-45 seconds (CPU) |
| Supported file types | PDF, DOCX, XLSX, TXT |
| Max concurrent users | 500 (with FAQ cache optimization) |
| Schools supported | 200+ (multi-tenant) |
| Monthly running cost | $0 (after hardware) |
| Uptime target | 99.5% (with auto-restart + monitoring) |
| Data privacy | 100% on-premises |

---

## 🏗️ Technology Stack

| Component | Choice | Why |
| --- | --- | --- |
| AI Model | Gemma 4 E4B (4B params, local) | Best quality-to-size ratio for instruction following |
| Embedding | Nomic Embed Text v1.5 | Fast, high-quality 768-dim embeddings |
| Vector DB | LanceDB | Embedded, no separate server, fast similarity search |
| Backend | FastAPI + Python | Async, fast, easy to maintain |
| Database | SQLite (WAL mode) | Zero-config, battle-tested, sufficient for scale |
| Frontend | Vanilla JS (no framework) | Zero build step, layman-maintainable |
| HTTPS | Caddy | Auto-SSL, 4-line config |
| Process management | systemd | Auto-restart, logging, built into Linux |

---

## 🔮 Future Potential

Things that can be added without architectural changes:

- **Voice input** — parents speak their question (browser Speech-to-Text API)
- **WhatsApp integration** — connect via WhatsApp Business API
- **Push notifications** — alert parents when new circular is uploaded
- **Teacher/Admin chat** — same system, different role filters
- **Multi-language translation** — auto-translate documents for regional language parents
- **Analytics dashboard** — trends, satisfaction scores, peak hours
- **Parent feedback** — thumbs up/down on answers for quality monitoring

---

## 💡 Bottom Line

This is not just a chatbot — it's a **communication layer** between schools and parents that:

1. **Works 24/7** — parents get answers at midnight, not just during office hours
2. **Never forgets** — every circular, policy, and notice is instantly queryable
3. **Gets smarter** — FAQ cache grows with usage, making it faster over time
4. **Costs nothing to run** — no API fees, no subscriptions, no per-message charges
5. **Respects privacy** — no student data leaves the school's server
6. **Requires zero training** — for parents (just chat) and admins (just a web panel)

