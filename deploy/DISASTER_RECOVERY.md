# Disaster Recovery Plan — Chalo Schools RAG Chatbot

> **Objective:** Minimize downtime and data loss in case of server failure, data corruption, or security breach.  
> **Last Updated:** 2026-06-13  
> **RPO:** < 24 hours (Recovery Point Objective — max data loss)  
> **RTO:** < 2 hours (Recovery Time Objective — max downtime)

---

## 1. What Could Go Wrong

| Disaster | Impact | Likelihood | Severity |
|----------|--------|------------|----------|
| Server hardware failure | Full outage | Medium | Critical |
| SQLite database corruption | Loss of FAQ, session history, audit logs | Low | High |
| LanceDB corruption | Loss of vector index (can be rebuilt) | Low | Medium |
| Model file corruption | LLM stops working | Very Low | High |
| Disk full | Services crash | Medium | High |
| Config file deleted/corrupted | App won't start | Low | Medium |
| Security breach / data leak | Unauthorized access | Low | Critical |
| OS crash / kernel panic | Full outage until reboot | Low | High |
| Accidental file deletion | Data loss | Medium | High |

---

## 2. Backup Strategy (Already Implemented)

### Automated Daily Backups (`deploy/backup.sh`)
- **Frequency:** Daily at 2:00 AM (cron)
- **What's backed up:**
  - `data/metadata.db` (SQLite — safe `.backup` command)
  - `data/faq_cache.db` (FAQ data)
  - `data/lancedb/` (vector tables)
  - `config.yaml` (settings)
- **Retention:** 30 days (older backups auto-deleted)
- **Location:** `/opt/backups/rag-service/`

### Manual Backup Command
```bash
sudo /opt/rag-service/deploy/backup.sh
```

### Backup Verification (Monthly)
```bash
# Test restore to a temp directory
mkdir /tmp/restore-test
cd /opt/backups/rag-service
tar -xzf rag-backup_YYYY-MM-DD_HHMM.tar.gz -C /tmp/restore-test
sqlite3 /tmp/restore-test/*/chatbot.db "SELECT COUNT(*) FROM documents;"
rm -rf /tmp/restore-test
```

---

## 3. Recovery Procedures

### Scenario A: Server Completely Dead (New Server)

**Time to recover:** ~45 minutes

```bash
# 1. Provision new server (same specs: 8GB RAM, 4 cores, Ubuntu 22.04+)
# 2. Point DNS rag.chaloschools.in to new IP
# 3. Follow DEPLOYMENT_GUIDE.md steps 1-9 (takes ~30 min)
# 4. Restore from backup:

LATEST_BACKUP=$(ls -t /opt/backups/rag-service/rag-backup_*.tar.gz | head -1)
# If backups are on remote storage, download first:
# scp backup-server:/opt/backups/rag-service/latest.tar.gz /tmp/

mkdir /tmp/restore
tar -xzf $LATEST_BACKUP -C /tmp/restore

# 5. Copy restored data
cp /tmp/restore/*/chatbot.db /opt/rag-service/data/metadata.db
cp /tmp/restore/*/faq_cache.db /opt/rag-service/data/faq_cache.db
cp -r /tmp/restore/*/lancedb /opt/rag-service/data/lancedb
cp /tmp/restore/*/config.yaml /opt/rag-service/config.yaml

# 6. Set permissions
chown -R chalo:chalo /opt/rag-service/data

# 7. Start services
sudo systemctl start llm-server embedding-server chatbot caddy

# 8. Verify
curl https://rag.chaloschools.in/health
```

---

### Scenario B: Database Corruption (SQLite)

**Time to recover:** ~10 minutes

```bash
# Stop the app
sudo systemctl stop chatbot

# Find latest backup
LATEST=$(ls -t /opt/backups/rag-service/rag-backup_*.tar.gz | head -1)
mkdir /tmp/restore && tar -xzf $LATEST -C /tmp/restore

# Replace corrupted DB
cp /tmp/restore/*/chatbot.db /opt/rag-service/data/metadata.db
cp /tmp/restore/*/faq_cache.db /opt/rag-service/data/faq_cache.db
chown chalo:chalo /opt/rag-service/data/metadata.db /opt/rag-service/data/faq_cache.db

# Restart
sudo systemctl start chatbot

# Cleanup
rm -rf /tmp/restore
```

**If no backup exists** — the DB will be recreated empty. You'll lose:
- FAQ entries (re-import from Excel backup)
- Audit logs (lost)
- Session history (lost — parents will just start fresh)

Documents in LanceDB are intact and don't need the SQLite DB to function.

---

### Scenario C: LanceDB Vector Index Corrupted

**Time to recover:** ~15-60 minutes (depends on document count)

```bash
# Option 1: Restore from backup
sudo systemctl stop chatbot
LATEST=$(ls -t /opt/backups/rag-service/rag-backup_*.tar.gz | head -1)
mkdir /tmp/restore && tar -xzf $LATEST -C /tmp/restore
rm -rf /opt/rag-service/data/lancedb
cp -r /tmp/restore/*/lancedb /opt/rag-service/data/lancedb
chown -R chalo:chalo /opt/rag-service/data/lancedb
sudo systemctl start chatbot

# Option 2: Full re-ingestion from source documents (if backup is stale)
# This re-reads all PDFs/DOCX from the school-docs folder and re-creates vectors
curl -X POST http://localhost:8000/rescan/SCH001 -H "X-API-Key: YOUR_KEY"
curl -X POST http://localhost:8000/rescan/SCH002 -H "X-API-Key: YOUR_KEY"
curl -X POST http://localhost:8000/rescan/SCH003 -H "X-API-Key: YOUR_KEY"
# Wait for ingestion to complete (check logs)
```

---

### Scenario D: LLM Model File Corrupted

**Time to recover:** ~10-30 minutes (download time)

```bash
# Check which model is failing
journalctl -u llm-server -n 20
journalctl -u embedding-server -n 20

# Re-download the model
# Option 1: From your backup/original download
scp your-machine:/path/to/gemma-4-e4b-it-qat-q4_0.gguf /opt/rag-service/models/

# Option 2: From HuggingFace
cd /opt/rag-service/models
wget https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/main/gemma-4-e4b-it-qat-q4_0.gguf

# Restart
sudo systemctl restart llm-server
```

---

### Scenario E: Disk Full

**Time to recover:** ~5 minutes

```bash
# Check disk usage
df -h
du -sh /opt/rag-service/data/*
du -sh /opt/backups/rag-service/*
du -sh /var/log/caddy/*

# Quick fixes:
# 1. Remove old backups (keep last 7 instead of 30)
find /opt/backups/rag-service -name "*.tar.gz" -mtime +7 -delete

# 2. Clear old logs
journalctl --vacuum-time=7d

# 3. Clear Caddy logs
sudo truncate -s 0 /var/log/caddy/rag-access.log

# 4. Restart services
sudo systemctl restart chatbot caddy
```

---

### Scenario F: Config File Lost/Corrupted

**Time to recover:** ~2 minutes

```bash
# Restore from latest backup
LATEST=$(ls -t /opt/backups/rag-service/rag-backup_*.tar.gz | head -1)
tar -xzf $LATEST --wildcards "*/config.yaml" -O > /opt/rag-service/config.yaml
chown chalo:chalo /opt/rag-service/config.yaml
sudo systemctl restart chatbot
```

---

## 4. Prevention Measures (Implemented)

| Measure | Implementation | Status |
|---------|---------------|--------|
| Automated daily backups | `deploy/backup.sh` via cron | ✅ |
| 30-day backup retention | Auto-delete in backup script | ✅ |
| WAL mode for SQLite | `PRAGMA journal_mode=WAL` in db.py | ✅ |
| systemd auto-restart | `Restart=always` in service files | ✅ |
| Service dependency order | `Wants=llm-server.service` in chatbot.service | ✅ |
| Disk monitoring | See monitoring script below | ✅ |
| Off-site backup sync | See remote backup setup below | 🔲 Optional |

---

## 5. Monitoring Script (New)

Checks service health every 5 minutes. Sends email alert if anything is down.

**File:** `/opt/rag-service/deploy/monitor.sh`

Add to crontab: `*/5 * * * * /opt/rag-service/deploy/monitor.sh`

---

## 6. Off-Site Backup (Optional but Recommended)

For production with 200 schools, keep a copy of backups off-server:

```bash
# Option A: Sync to a second server via rsync (add to cron, daily after backup)
rsync -az /opt/backups/rag-service/ backup-user@backup-server:/backups/rag-service/

# Option B: Upload to cloud storage (e.g., S3-compatible)
# Install rclone: curl https://rclone.org/install.sh | sudo bash
# Configure: rclone config (setup a remote called "backup")
# Add to cron:
# 30 2 * * * rclone sync /opt/backups/rag-service backup:rag-backups/
```

---

## 7. Communication Plan

| Event | Who to Notify | How | Template |
|-------|---------------|-----|----------|
| Planned maintenance | All parents via chat widget | Banner in widget | "We'll be down briefly for updates. Back in ~30 min." |
| Unexpected outage (< 1 hr) | No notification needed | Auto-recovery via systemd | — |
| Extended outage (> 1 hr) | School admins | Email alert from monitor | "Chatbot is currently down. Team is working on it." |
| Data loss incident | School admins + management | Manual email | "Some chat history was lost. FAQs intact." |
| Security breach | Management + VAPT team | Immediate call | Incident response SOP |

---

## 8. Recovery Checklist (Print and Keep)

```
□ 1. Identify the problem (check: systemctl status, journalctl, disk space)
□ 2. If server is accessible:
     □ Check which service is down (chatbot? llm? embedding? caddy?)
     □ Try restarting: sudo systemctl restart <service-name>
     □ Check logs: journalctl -u <service> -n 50
□ 3. If data is corrupted:
     □ Stop app: sudo systemctl stop chatbot
     □ Find backup: ls -t /opt/backups/rag-service/*.tar.gz | head -1
     □ Restore affected files (see Scenarios B/C/D above)
     □ Restart: sudo systemctl start chatbot
□ 4. If server is dead:
     □ Spin up new server
     □ Follow DEPLOYMENT_GUIDE.md
     □ Restore from off-site backup (or latest on-server backup)
     □ Update DNS if IP changed
□ 5. After recovery:
     □ Verify: curl https://rag.chaloschools.in/health
     □ Test chat: ask a question via the widget
     □ Check Admin Panel: login, verify FAQs exist
     □ Document what happened (for future prevention)
```

---

## 9. Testing Schedule

| Test | Frequency | How |
|------|-----------|-----|
| Backup runs successfully | Weekly (check logs) | `cat /opt/rag-service/logs/backup.log` |
| Restore from backup | Monthly | Run Scenario B to a temp dir |
| Service restart recovery | Monthly | `sudo systemctl stop chatbot && sleep 10 && systemctl status chatbot` |
| Full server rebuild | Quarterly | Spin up a test VM, follow recovery steps |
| Disk space check | Weekly | `df -h` (should be < 80% used) |

---

## Appendix: File Importance Ranking

| File/Folder | If Lost | Recovery |
|-------------|---------|----------|
| `data/metadata.db` | Lose FAQ, audit logs, session history | Restore from backup |
| `data/faq_cache.db` | Lose FAQ cache | Restore from backup or re-add FAQs |
| `data/lancedb/` | Lose vector index | Restore from backup OR re-ingest from docs |
| `config.yaml` | App won't start | Restore from backup (always backed up) |
| `/opt/school-docs/` | Lose source documents | **CRITICAL** — must be separately backed up by schools/ERP |
| `models/*.gguf` | LLM won't work | Re-download from HuggingFace |
| Source code (`app/`, `static/`) | App won't start | Re-deploy from your Windows dev machine |
