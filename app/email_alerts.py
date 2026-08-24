"""
Email Alerts Module.

Sends email notifications when questions go unanswered (fallback triggered).
Configurable: sender, recipient, SMTP settings - all from config.yaml.

Uses Python's built-in smtplib (no external deps needed).
"""
import smtplib
import threading
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from app.config import _cfg


# Load email config
_email_cfg = _cfg.get("email_alerts", {})
SMTP_HOST = _email_cfg.get("smtp_host", "")
SMTP_PORT = _email_cfg.get("smtp_port", 587)
SMTP_USER = _email_cfg.get("smtp_user", "")
SMTP_PASSWORD = _email_cfg.get("smtp_password", "")
SENDER_EMAIL = _email_cfg.get("sender_email", "")
RECIPIENT_EMAILS = _email_cfg.get("recipient_emails", [])  # List of emails
ENABLED = _email_cfg.get("enabled", False) and SMTP_HOST and SENDER_EMAIL and RECIPIENT_EMAILS


def send_unanswered_alert(question: str, school_id: str, session_id: str = ""):
    """
    Send email alert for an unanswered question.
    Runs in a background thread to not block the response.
    """
    if not ENABLED:
        return

    # Run in background thread (don't slow down the chat response)
    thread = threading.Thread(
        target=_send_email,
        args=(question, school_id, session_id),
        daemon=True
    )
    thread.start()


def _send_email(question: str, school_id: str, session_id: str):
    """Actually send the email (runs in background thread)."""
    try:
        school_name = _cfg.get("schools", {}).get(school_id, {}).get("name", school_id)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        subject = f"[Unanswered] {school_name} - Parent question needs attention"

        html_body = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
            <div style="background: #1a5276; color: white; padding: 16px 20px; border-radius: 8px 8px 0 0;">
                <h2 style="margin: 0; font-size: 16px;">⚠️ Unanswered Question Alert</h2>
            </div>
            <div style="border: 1px solid #e2e8f0; border-top: none; padding: 20px; border-radius: 0 0 8px 8px;">
                <table style="width: 100%; border-collapse: collapse;">
                    <tr>
                        <td style="padding: 8px 0; color: #64748b; width: 120px;"><strong>School:</strong></td>
                        <td style="padding: 8px 0;">{school_name} ({school_id})</td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0; color: #64748b;"><strong>Time:</strong></td>
                        <td style="padding: 8px 0;">{timestamp}</td>
                    </tr>
                    <tr>
                        <td style="padding: 8px 0; color: #64748b;"><strong>Session:</strong></td>
                        <td style="padding: 8px 0; font-family: monospace; font-size: 12px;">{session_id}</td>
                    </tr>
                </table>
                <div style="background: #f8fafc; border-left: 4px solid #e74c3c; padding: 12px 16px; margin: 16px 0; border-radius: 0 4px 4px 0;">
                    <p style="margin: 0; color: #1a1a2e; font-size: 15px;"><strong>Question:</strong></p>
                    <p style="margin: 8px 0 0 0; color: #1a1a2e; font-size: 15px;">{question}</p>
                </div>
                <p style="color: #64748b; font-size: 13px; margin-top: 16px;">
                    This question was asked by a parent but the chatbot could not find a relevant answer in the school documents.
                    Consider adding this as an FAQ or uploading a relevant document.
                </p>
                <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 16px 0;">
                <p style="color: #94a3b8; font-size: 11px; margin: 0;">
                    Sent by Chalo Schools RAG Chatbot • To manage alerts, go to Admin Panel → Settings
                </p>
            </div>
        </div>
        """

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = SENDER_EMAIL
        msg["To"] = ", ".join(RECIPIENT_EMAILS)

        # Plain text fallback
        plain_body = f"""Unanswered Question Alert
School: {school_name} ({school_id})
Time: {timestamp}
Session: {session_id}

Question: {question}

This question was asked by a parent but the chatbot could not find a relevant answer.
Consider adding this as an FAQ or uploading a relevant document.
"""
        msg.attach(MIMEText(plain_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        # Send via SMTP
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)

    except Exception as e:
        # Log but don't crash - emails are non-critical
        print(f"[EMAIL ALERT ERROR] Failed to send: {e}")


def get_email_config() -> dict:
    """Return current email alert config (for admin panel display)."""
    return {
        "enabled": ENABLED,
        "smtp_host": SMTP_HOST,
        "smtp_port": SMTP_PORT,
        "sender_email": SENDER_EMAIL,
        "recipient_emails": RECIPIENT_EMAILS,
    }


def update_email_config(new_config: dict):
    """
    Update email config at runtime (from admin panel).
    NOTE: This only updates in-memory. For persistence, admin panel
    should also write to config.yaml (or use a DB setting).
    """
    global SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SENDER_EMAIL, RECIPIENT_EMAILS, ENABLED

    SMTP_HOST = new_config.get("smtp_host", SMTP_HOST)
    SMTP_PORT = new_config.get("smtp_port", SMTP_PORT)
    SMTP_USER = new_config.get("smtp_user", SMTP_USER)
    SMTP_PASSWORD = new_config.get("smtp_password", SMTP_PASSWORD)
    SENDER_EMAIL = new_config.get("sender_email", SENDER_EMAIL)
    RECIPIENT_EMAILS = new_config.get("recipient_emails", RECIPIENT_EMAILS)
    ENABLED = new_config.get("enabled", ENABLED) and SMTP_HOST and SENDER_EMAIL and RECIPIENT_EMAILS
