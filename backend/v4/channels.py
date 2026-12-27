"""Local notification routing. Secrets and recipient addresses stay on the server.

Explicit opt-in: PHONES_ALLOW_EXTERNAL=1. Telegram uses PHONES_TELEGRAM_TOKEN
and PHONES_TELEGRAM_CHAT_ID. Mail uses PHONES_SMTP_HOST, PHONES_SMTP_PORT
(default 465), PHONES_SMTP_USER, PHONES_SMTP_PASSWORD, PHONES_SMTP_FROM
(default user), PHONES_SMTP_TO. Either implicit TLS (465) or required STARTTLS.
No secret or provider error detail may be sent to clients.
"""
from email.message import EmailMessage
from email.headerregistry import Address
import http.client
import json
import os
import re
import smtplib
import ssl

from .watch import CHANNELS, _clean


TIMEOUT = 8


def _telegram_config():
    token = os.getenv("PHONES_TELEGRAM_TOKEN", "")
    chat_id = os.getenv("PHONES_TELEGRAM_CHAT_ID", "")
    if (re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{15,180}", token)
            and re.fullmatch(r"-?[0-9]{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31}", chat_id)):
        return token, chat_id
    return None


def _address(s):
    if not s or not s.isascii() or not s.isprintable() or len(s) > 254:
        return False
    try:
        addr = Address(addr_spec=s)
        return bool(addr.domain and addr.username and addr.addr_spec == s)
    except (TypeError, ValueError, IndexError):
        return False


def _smtp_config():
    host = os.getenv("PHONES_SMTP_HOST", "")
    user = os.getenv("PHONES_SMTP_USER", "")
    password = os.getenv("PHONES_SMTP_PASSWORD", "")
    sender = os.getenv("PHONES_SMTP_FROM", user)
    recipient = os.getenv("PHONES_SMTP_TO", "")
    port_s = os.getenv("PHONES_SMTP_PORT", "465")
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", host)
            or not re.fullmatch(r"[0-9]{1,5}", port_s)
            or not 1 <= int(port_s) <= 65535 or not user or not password
            or not _address(sender) or not _address(recipient)):
        return None
    return host, int(port_s), user, password, sender, recipient


def status():
    """Configuration readiness. No test requests and no access to the user's browser."""
    result = dict(site="ready", browser="ready", telegram="disabled", email="disabled")
    if os.getenv("PHONES_ALLOW_EXTERNAL") == "1":
        for name, config in (("telegram", _telegram_config), ("email", _smtp_config)):
            try:
                result[name] = "ready" if config() else "missing"
            except Exception:
                result[name] = "missing"
    return result


def _telegram(title, body):
    # Fixed HTTPS destination, no redirects, no markup parsing or link previews.
    token, chat_id = _telegram_config()
    payload = json.dumps({
        "chat_id": chat_id, "text": title + "\n" + body,
        "link_preview_options": {"is_disabled": True}
    }, ensure_ascii=False).encode("utf-8")
    conn = http.client.HTTPSConnection("api.telegram.org", timeout=TIMEOUT,
                                      context=ssl.create_default_context())
    try:
        conn.request("POST", f"/bot{token}/sendMessage", payload,
                     {"Content-Type": "application/json; charset=utf-8"})
        reply = conn.getresponse()
        return reply.status == 200 and json.loads(reply.read(65536)).get("ok") is True
    finally:
        conn.close()


def _email(title, body):
    host, port, user, password, sender, recipient = _smtp_config()
    mail = EmailMessage()
    mail["From"], mail["To"], mail["Subject"] = sender, recipient, title
    mail.set_content(body)
    context = ssl.create_default_context()
    transport = (smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=context)
                 if port == 465 else smtplib.SMTP(host, port, timeout=TIMEOUT))
    with transport as smtp:
        if port != 465:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
        smtp.login(user, password)
        return not smtp.send_message(mail, from_addr=sender, to_addrs=[recipient])


def deliver(event, settings):
    """Dispatch an already committed *new* event only. Caller owns durable de-duplication.

    Local browser notices are queued, not declared delivered before browser permission.
    A channel is active only if selected both at event creation and at dispatch time.
    """
    selected = settings.get("channels", {"site": True})
    configured = status()
    results = {}
    for channel in CHANNELS:
        if selected.get(channel) is not True or channel not in event.get("channels", []):
            continue
        if channel == "site":
            results[channel] = "recorded"
        elif channel == "browser":
            results[channel] = "queued"
        elif configured[channel] != "ready":
            results[channel] = configured[channel]
        else:
            try:
                # The event label and text are the only transmitted fields.
                fn = _telegram if channel == "telegram" else _email
                ok = fn(_clean(event["title"], 180), _clean(event["text"], 1500))
                results[channel] = "sent" if ok else "failed"
            except Exception:
                # Never return a stack trace, token, provider body, address, or URL.
                results[channel] = "failed"
    return results
