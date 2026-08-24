#!/bin/bash
# Chalo Schools RAG — Health Monitor
# Add to crontab: */5 * * * * /opt/rag-service/deploy/monitor.sh
# Checks all services and sends alert email if anything is down.

set -e

# ─── Config ──────────────────────────────────────────────────
APP_URL="http://localhost:8000"
ALERT_EMAIL="admin@chaloschools.in"  # Change this
FROM_EMAIL="chatbot@chaloschools.in"  # Change this
LOG_FILE="/opt/rag-service/logs/monitor.log"
STATE_FILE="/opt/rag-service/data/.monitor_state"
DISK_THRESHOLD=85  # Alert if disk usage exceeds this %

# ─── Check Functions ─────────────────────────────────────────

check_service() {
    local name=$1
    if systemctl is-active --quiet "$name"; then
        echo "✅ $name: running"
        return 0
    else
        echo "❌ $name: DOWN"
        return 1
    fi
}

check_health_endpoint() {
    local response
    response=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "$APP_URL/health" 2>/dev/null)
    if [ "$response" = "200" ]; then
        echo "✅ API health: OK"
        return 0
    else
        echo "❌ API health: FAILED (HTTP $response)"
        return 1
    fi
}

check_disk() {
    local usage
    usage=$(df / | tail -1 | awk '{print $5}' | sed 's/%//')
    if [ "$usage" -gt "$DISK_THRESHOLD" ]; then
        echo "⚠️  Disk usage: ${usage}% (threshold: ${DISK_THRESHOLD}%)"
        return 1
    else
        echo "✅ Disk usage: ${usage}%"
        return 0
    fi
}

# ─── Main Check ──────────────────────────────────────────────

TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
ISSUES=""

echo "[$TIMESTAMP] Running health check..." >> "$LOG_FILE"

# Check each service
check_service "chatbot" >> "$LOG_FILE" 2>&1 || ISSUES="${ISSUES}\n- chatbot service is DOWN"
check_service "llm-server" >> "$LOG_FILE" 2>&1 || ISSUES="${ISSUES}\n- llm-server is DOWN"
check_service "embedding-server" >> "$LOG_FILE" 2>&1 || ISSUES="${ISSUES}\n- embedding-server is DOWN"
check_service "caddy" >> "$LOG_FILE" 2>&1 || ISSUES="${ISSUES}\n- caddy (HTTPS) is DOWN"

# Check API health
check_health_endpoint >> "$LOG_FILE" 2>&1 || ISSUES="${ISSUES}\n- API health endpoint not responding"

# Check disk
check_disk >> "$LOG_FILE" 2>&1 || ISSUES="${ISSUES}\n- Disk usage above ${DISK_THRESHOLD}%"

# ─── Send Alert if Issues Found ──────────────────────────────

if [ -n "$ISSUES" ]; then
    echo "[$TIMESTAMP] ALERT: Issues found!" >> "$LOG_FILE"
    echo -e "$ISSUES" >> "$LOG_FILE"

    # Only send email if this is a NEW issue (avoid spam every 5 min)
    ISSUE_HASH=$(echo "$ISSUES" | md5sum | cut -d' ' -f1)
    LAST_HASH=""
    [ -f "$STATE_FILE" ] && LAST_HASH=$(cat "$STATE_FILE")

    if [ "$ISSUE_HASH" != "$LAST_HASH" ]; then
        # New issue — send alert
        echo "$ISSUE_HASH" > "$STATE_FILE"

        SUBJECT="🚨 RAG Chatbot Alert — Service Issues Detected"
        BODY="Time: $TIMESTAMP\nServer: $(hostname)\n\nIssues detected:\n$ISSUES\n\n---\nAction needed: SSH into the server and check logs.\n\nQuick commands:\n  journalctl -u chatbot -n 50\n  journalctl -u llm-server -n 50\n  df -h\n\n---\nSent by /opt/rag-service/deploy/monitor.sh"

        # Send via mail command (requires mailutils installed)
        echo -e "$BODY" | mail -s "$SUBJECT" -r "$FROM_EMAIL" "$ALERT_EMAIL" 2>/dev/null || true

        echo "[$TIMESTAMP] Alert email sent to $ALERT_EMAIL" >> "$LOG_FILE"
    else
        echo "[$TIMESTAMP] Same issue as before — skipping email (already alerted)" >> "$LOG_FILE"
    fi
else
    # All clear — remove state file
    [ -f "$STATE_FILE" ] && rm -f "$STATE_FILE"
    echo "[$TIMESTAMP] All services healthy ✅" >> "$LOG_FILE"
fi
