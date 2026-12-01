"""Every outbound message goes through here. It is always logged; it is only delivered
when that channel's env vars are set."""
import smtplib
from email.message import EmailMessage
from typing import Literal

import httpx

from opsdesk.config import settings
from opsdesk.db import connect, now


def _email(to, subject, body):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.SMTP_FROM or settings.SMTP_USER, to, subject
    msg.set_content(body)
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as s:
        s.starttls()
        if settings.SMTP_USER:
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        s.send_message(msg)


def _telegram(to, subject, body):
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    r = httpx.post(url, json={"chat_id": to or settings.TELEGRAM_CHAT_ID, "text": f"{subject}\n\n{body}"}, timeout=15)
    r.raise_for_status()


def send(channel: Literal["email", "sms", "telegram"], to: str, subject: str, body: str, ref: str = "") -> int:
    conn = connect()
    cur = conn.execute(
        "INSERT INTO outbox (channel, to_addr, subject, body, ref, status, created_at) VALUES (?,?,?,?,?, 'logged', ?)",
        (channel, to, subject, body, ref, now()),
    )
    sender = {
        "email": _email if settings.SMTP_HOST else None,
        "telegram": _telegram if settings.TELEGRAM_BOT_TOKEN and (to or settings.TELEGRAM_CHAT_ID) else None,
    }.get(channel)  # sms has no real sender
    if sender and not settings.PUBLIC_DEMO:  # a public demo never delivers, whatever is configured
        try:
            sender(to, subject, body)
            conn.execute("UPDATE outbox SET status='sent' WHERE id=?", (cur.lastrowid,))
        except Exception as e:
            err = str(e).replace(settings.TELEGRAM_BOT_TOKEN, "***") if settings.TELEGRAM_BOT_TOKEN else str(e)  # httpx errors carry the bot URL
            conn.execute("UPDATE outbox SET status='error', error=? WHERE id=?", (err, cur.lastrowid))
    return cur.lastrowid
