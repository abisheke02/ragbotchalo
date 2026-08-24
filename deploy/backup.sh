#!/bin/bash
# Chalo Schools RAG — Daily Backup Script
# Add to crontab: 0 2 * * * /opt/rag-service/deploy/backup.sh
# Runs at 2 AM daily

set -e

# ─── Config ──────────────────────────────────────────────────
BACKUP_DIR="/opt/backups/rag-service"
APP_DIR="/opt/rag-service"
RETENTION_DAYS=30
DATE=$(date +%Y-%m-%d_%H%M)
BACKUP_NAME="rag-backup_${DATE}"
BACKUP_PATH="${BACKUP_DIR}/${BACKUP_NAME}"

# ─── Create backup directory ─────────────────────────────────
mkdir -p "${BACKUP_PATH}"

# ─── SQLite backup (safe — uses .backup command) ─────────────
echo "[$(date)] Starting SQLite backup..."
if [ -f "${APP_DIR}/data/chatbot.db" ]; then
    sqlite3 "${APP_DIR}/data/chatbot.db" ".backup '${BACKUP_PATH}/chatbot.db'"
    echo "[$(date)] SQLite backup done."
else
    echo "[$(date)] WARNING: chatbot.db not found, skipping."
fi

# ─── FAQ cache DB ────────────────────────────────────────────
if [ -f "${APP_DIR}/data/faq_cache.db" ]; then
    sqlite3 "${APP_DIR}/data/faq_cache.db" ".backup '${BACKUP_PATH}/faq_cache.db'"
    echo "[$(date)] FAQ cache backup done."
fi

# ─── LanceDB vector tables ───────────────────────────────────
echo "[$(date)] Backing up LanceDB..."
if [ -d "${APP_DIR}/data/lancedb" ]; then
    cp -r "${APP_DIR}/data/lancedb" "${BACKUP_PATH}/lancedb"
    echo "[$(date)] LanceDB backup done."
fi

# ─── Config file ─────────────────────────────────────────────
cp "${APP_DIR}/config.yaml" "${BACKUP_PATH}/config.yaml"

# ─── Compress ────────────────────────────────────────────────
echo "[$(date)] Compressing..."
cd "${BACKUP_DIR}"
tar -czf "${BACKUP_NAME}.tar.gz" "${BACKUP_NAME}"
rm -rf "${BACKUP_PATH}"
echo "[$(date)] Backup saved: ${BACKUP_DIR}/${BACKUP_NAME}.tar.gz"

# ─── Cleanup old backups ─────────────────────────────────────
echo "[$(date)] Removing backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_DIR}" -name "rag-backup_*.tar.gz" -mtime +${RETENTION_DAYS} -delete

# ─── Summary ─────────────────────────────────────────────────
BACKUP_SIZE=$(du -sh "${BACKUP_DIR}/${BACKUP_NAME}.tar.gz" | cut -f1)
echo "[$(date)] ✅ Backup complete! Size: ${BACKUP_SIZE}"
echo "[$(date)] Total backups: $(ls ${BACKUP_DIR}/rag-backup_*.tar.gz 2>/dev/null | wc -l)"
