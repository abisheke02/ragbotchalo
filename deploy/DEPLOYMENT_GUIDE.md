# Deployment Guide — Chalo Schools RAG Chatbot

> **Target:** Fresh Ubuntu 22.04/24.04 LTS server  
> **Domain:** rag.chaloschools.in  
> **Time needed:** ~30 minutes

---

## Prerequisites

- A Linux server (Ubuntu 22.04+ recommended, 8GB+ RAM, 4+ CPU cores)
- Domain `rag.chaloschools.in` pointed to your server's IP (A record in DNS)
- SSH access to the server
- The project folder (`rag-service/`) on your local machine

---

## Step 1: Server Setup

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install essentials
sudo apt install -y python3.11 python3.11-venv python3-pip sqlite3 git curl unzip

# Create app user (no login shell — security)
sudo useradd -r -m -d /opt/rag-service -s /bin/false chalo
```

---

## Step 2: Upload Project Files

From your Windows machine, use WinSCP or scp:

```bash
# From your Windows terminal (PowerShell):
scp -r "D:\Downloads\rag-service\rag-service\*" user@your-server:/tmp/rag-upload/

# On the server:
sudo mkdir -p /opt/rag-service
sudo cp -r /tmp/rag-upload/* /opt/rag-service/
sudo chown -R chalo:chalo /opt/rag-service
```

---

## Step 3: Python Environment

```bash
sudo -u chalo bash -c '
cd /opt/rag-service
python3.11 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
'
```

---

## Step 4: Create Data & Logs Directories

```bash
sudo mkdir -p /opt/rag-service/data
sudo mkdir -p /opt/rag-service/logs
sudo mkdir -p /opt/school-docs
sudo mkdir -p /opt/backups/rag-service
sudo chown -R chalo:chalo /opt/rag-service/data /opt/rag-service/logs /opt/school-docs /opt/backups/rag-service
```

---

## Step 5: Upload Models

Upload your GGUF model files to `/opt/rag-service/models/`:

```bash
sudo mkdir -p /opt/rag-service/models
# Upload via scp:
# scp gemma-4-e4b-it-qat-q4_0.gguf user@server:/opt/rag-service/models/
# scp nomic-embed-text-v1.5.Q8_0.gguf user@server:/opt/rag-service/models/
sudo chown -R chalo:chalo /opt/rag-service/models
```

---

## Step 6: Upload llama.cpp Server Binary

Download the pre-built `llama-server` for Linux:

```bash
cd /tmp
curl -L https://github.com/ggerganov/llama.cpp/releases/latest/download/llama-server-linux-x86_64 -o llama-server
chmod +x llama-server
sudo mv llama-server /opt/rag-service/llama-server
sudo chown chalo:chalo /opt/rag-service/llama-server
```

> **Note:** If the above URL doesn't work, go to https://github.com/ggerganov/llama.cpp/releases and download the latest Linux server binary manually.

---

## Step 7: Update config.yaml

Edit `/opt/rag-service/config.yaml`:

```bash
sudo -u chalo nano /opt/rag-service/config.yaml
```

Make sure these paths are correct:
```yaml
schools:
  SCH001:
    name: "PLG1"
    doc_folder: "/opt/school-docs/SCH001"
  SCH002:
    name: "PLG"
    doc_folder: "/opt/school-docs/SCH002"
  SCH003:
    name: "SMHS"
    doc_folder: "/opt/school-docs/SCH003"

jwt:
  secret: "YOUR_PRODUCTION_SECRET_HERE"  # ← CHANGE THIS!
  algorithm: "HS256"
```

**⚠️ IMPORTANT:** Change the JWT secret to a strong random string for production!

Generate one with: `python3 -c "import secrets; print(secrets.token_hex(32))"`

---

## Step 8: Install Systemd Services

```bash
# Copy service files
sudo cp /opt/rag-service/deploy/llm-server.service /etc/systemd/system/
sudo cp /opt/rag-service/deploy/embedding-server.service /etc/systemd/system/
sudo cp /opt/rag-service/deploy/chatbot.service /etc/systemd/system/

# Reload systemd
sudo systemctl daemon-reload

# Enable (auto-start on boot)
sudo systemctl enable llm-server embedding-server chatbot

# Start services (order matters — LLM first)
sudo systemctl start llm-server
sleep 5
sudo systemctl start embedding-server
sleep 3
sudo systemctl start chatbot

# Check status
sudo systemctl status chatbot llm-server embedding-server
```

---

## Step 9: Install Caddy (HTTPS)

```bash
# Install Caddy
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update
sudo apt install caddy

# Copy Caddyfile
sudo cp /opt/rag-service/deploy/Caddyfile /etc/caddy/Caddyfile

# Restart Caddy
sudo systemctl restart caddy
sudo systemctl enable caddy
```

Caddy will automatically provision a TLS certificate from Let's Encrypt within seconds.

---

## Step 10: Setup Backups

```bash
# Make backup script executable
sudo chmod +x /opt/rag-service/deploy/backup.sh

# Add to crontab (runs daily at 2 AM)
sudo crontab -e
# Add this line:
# 0 2 * * * /opt/rag-service/deploy/backup.sh >> /opt/rag-service/logs/backup.log 2>&1
```

---

## Step 11: Upload School Documents

Create folders for each school and drop PDF/DOCX/XLSX files:

```bash
sudo mkdir -p /opt/school-docs/SCH001
sudo mkdir -p /opt/school-docs/SCH002
sudo mkdir -p /opt/school-docs/SCH003
sudo chown -R chalo:chalo /opt/school-docs
```

Upload documents via SCP/SFTP. The folder watcher will auto-ingest them within 5 minutes.

---

## Step 12: Verify Everything

```bash
# Check services are running
sudo systemctl status chatbot llm-server embedding-server caddy

# Test locally
curl http://localhost:8000/health

# Test HTTPS (from anywhere)
curl https://rag.chaloschools.in/health

# Check logs if something fails
journalctl -u chatbot -n 50
journalctl -u llm-server -n 50
journalctl -u caddy -n 50
```

---

## Firewall Setup

```bash
# Allow only HTTP/HTTPS (Caddy handles SSL)
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 22/tcp   # SSH
sudo ufw enable

# Port 8000, 11435, 8080 are NOT exposed — only Caddy can reach them (localhost)
```

---

## Useful Commands

| Action | Command |
|--------|---------|
| Restart chatbot | `sudo systemctl restart chatbot` |
| Restart LLM | `sudo systemctl restart llm-server` |
| View chatbot logs | `journalctl -u chatbot -f` |
| View LLM logs | `journalctl -u llm-server -f` |
| Check disk space | `df -h` |
| Manual backup | `sudo /opt/rag-service/deploy/backup.sh` |
| Rescan docs (all schools) | `curl -X POST http://localhost:8000/rescan/SCH001 -H "X-API-Key: rkbala"` |

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| Caddy fails to get certificate | Check DNS A record points to server IP. Port 80 must be open. |
| LLM server OOM killed | Increase server RAM or use smaller model. Check with `journalctl -u llm-server` |
| Chatbot won't start | Check `journalctl -u chatbot -n 100`. Usually a missing dependency or config error. |
| Slow responses | LLM running on CPU — expected 10-30s per response. Add GPU or reduce `max_tokens`. |
| Backup fails | Check `/opt/rag-service/logs/backup.log`. Usually permissions or disk space. |

---

## Security Checklist (VAPT)

- [x] JWT authentication required for /chat
- [x] Rate limiting (30 req/min per IP)
- [x] Security headers (CSP, HSTS, X-Frame-Options)
- [x] CORS whitelist (chaloschools.in only)
- [x] HTTPS enforced (Caddy auto-redirect)
- [x] Internal ports not exposed (8000, 11435, 8080 on localhost only)
- [x] No directory listing
- [x] Input sanitization + prompt injection detection
- [x] Audit logging of all queries
- [x] Least-privilege systemd services (NoNewPrivileges, ProtectSystem)
- [ ] Change default API key from "rkbala" to strong secret
- [ ] Change JWT secret to production value
- [ ] Disable dev endpoints in production (if any)
- [ ] Run `sudo lynis audit system` for OS-level hardening
