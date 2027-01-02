"""
Gmail SMTP sender (outreach + rich Daily 1-Tap WhatsApp Dispatch Digest + Mini-Demo Concepts
+ Pending Follow-Ups Today) and IMAP reply monitor.
"""
from __future__ import annotations

import email
import html
import imaplib
import os
import smtplib
import ssl
import urllib.parse
from datetime import datetime, timedelta
from email.header import decode_header
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, Dict, List, Tuple

from utils import PKT, normalize_pk_phone, now_pkt

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993


def _get_creds() -> Tuple[str, str]:
    addr = os.getenv("GMAIL_ADDRESS", "").strip()
    pwd = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    return addr, pwd


def is_email_configured() -> bool:
    addr, pwd = _get_creds()
    return bool(addr and pwd and "your_email" not in addr and "xxxx" not in pwd)


def _send_mime(to_addr: str, msg: MIMEMultipart) -> Tuple[bool, str]:
    addr, pwd = _get_creds()
    if not is_email_configured():
        return False, "Gmail credentials not configured in .env / Secrets"
    msg["From"] = addr
    msg["To"] = to_addr
    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx, timeout=20) as server:
            server.login(addr, pwd)
            server.sendmail(addr, [to_addr], msg.as_string())
        return True, f"Sent email to {to_addr}"
    except Exception as exc:
        return False, f"Gmail SMTP error: {exc}"


def send_outreach_email(to_email: str, subject: str, body_text: str, dry_run: bool = False) -> Tuple[bool, str]:
    if dry_run:
        return True, f"DRY_RUN: Would email {to_email} ({subject})"
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg.attach(MIMEText(body_text, "plain", "utf-8"))
    return _send_mime(to_email, msg)


def send_status_email(subject: str, text_body: str, html_body: str = "") -> Tuple[bool, str]:
    addr, _ = _get_creds()
    if not addr:
        return False, "GMAIL_ADDRESS not set"
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    if html_body:
        msg.attach(MIMEText(html_body, "html", "utf-8"))
    return _send_mime(addr, msg)


def _wa_url(phone: str, text: str) -> str:
    return f"https://wa.me/{phone}?text={urllib.parse.quote(text, safe='')}"


def _mailto_url(email_addr: str, subject: str, body: str) -> str:
    return (
        f"mailto:{urllib.parse.quote(email_addr, safe='@._-')}?"
        f"subject={urllib.parse.quote(subject, safe='')}&"
        f"body={urllib.parse.quote(body, safe='')}"
    )


def _resolve_wa_phone(contact: str) -> str:
    """Normalizes a contact string to a digits-only PK WhatsApp number if possible."""
    raw = (contact or "").strip()
    if not raw:
        return ""
    if raw.isdigit():
        return raw
    return normalize_pk_phone(raw) or ""


def _calc_days_ago(timestamp_str: str, default: int = 3) -> int:
    if not timestamp_str:
        return default
    try:
        dt = datetime.fromisoformat(str(timestamp_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=PKT)
        delta_days = (now_pkt() - dt.astimezone(PKT)).days
        return max(1, delta_days)
    except Exception:
        return default


def send_daily_digest_email(
    *,
    mode: str,
    dry_run: bool,
    summary_text: str,
    leads_detail: List[Dict[str, Any]],
    pending_follow_ups: List[Dict[str, Any]],
    follow_up_msg_fn,
) -> Tuple[bool, str]:
    """
    Sends a clean HTML + plain text Daily Dispatch Digest containing:
      - Run summary (mode, counts)
      - Single 1-Tap Send Full Message WhatsApp button for WhatsApp leads
      - Auto Mini-Demo Concept (3-line website idea) for each lead
      - Pending Follow-Ups Today (+3 days) with 1-tap bump links
    """
    text_lines = [
        f"Karachi Lead Bot Daily Digest — {now_pkt().strftime('%Y-%m-%d %H:%M PKT')}",
        f"Mode: {mode.upper()} {'(DRY RUN)' if dry_run else '(LIVE)'}",
        summary_text,
        "",
    ]

    html_cards = []
    for i, item in enumerate(leads_detail, 1):
        name = item.get("name", "Unknown")
        cat = item.get("category", "")
        city = item.get("city", "")
        region = item.get("region", "pakistan")
        language = item.get("language", "hinglish")
        address = item.get("address", "")
        hours = item.get("opening_hours", "")
        instagram = item.get("instagram", "")
        source_url = item.get("source_url", "")
        trust_score = int(item.get("trust_score", 0) or 0)
        place_url = item.get("place_url", "")
        rating = item.get("rating", "")
        review_count = item.get("review_count", "")
        status = item.get("status", "")
        channel = item.get("channel", "")
        contact = item.get("contact", "")
        wa_digits = _resolve_wa_phone(contact) if channel == "whatsapp" else ""
        m1 = item.get("msg_part1", "")
        m2 = item.get("msg_part2", "")
        demo = item.get("demo_concept", "")

        region_tag = "🌍 INTL" if region == "international" else "🇵🇰 PK"
        text_lines.append(f"{i}. [{region_tag}] {name} ({cat}{' · ' + city if city else ''}) — [{channel}/{status}] {contact}")
        if trust_score:
            text_lines.append(f"   Trust Score: {trust_score}/100")
        if rating or review_count:
            text_lines.append(f"   Rating: {rating} ({review_count})")
        if address:
            text_lines.append(f"   Address: {address}")
        if hours:
            text_lines.append(f"   Hours: {hours}")
        if instagram:
            text_lines.append(f"   Instagram: {instagram}")
        if source_url or place_url:
            text_lines.append(f"   Link: {source_url or place_url}")
        if demo:
            text_lines.append(f"   Demo Idea: {demo.replace(chr(10), ' | ')}")
        if channel == "whatsapp" and wa_digits:
            full_msg = f"{m1}\n\n{m2}".strip() if (m1 and m2) else (m1 or m2)
            text_lines.append(f"   1-Tap Send: {_wa_url(wa_digits, full_msg)}")
        text_lines.append("")

        badge_color = "#25D366" if status in ("sent", "cloud_queued", "fallback_emailed") else "#555"
        region_color = "#7c3aed" if region == "international" else "#0f766e"
        buttons_html = ""
        btn_parts = []
        full_msg = f"{m1}\n\n{m2}".strip() if (m1 and m2) else (m1 or m2)
        direct_email = contact if ("@" in contact and "." in contact) else ""
        intl_wa_digits = ""
        if not wa_digits and contact and "@" not in contact and "http" not in contact.lower():
            d = "".join(ch for ch in contact if ch.isdigit())
            if 10 <= len(d) <= 15:
                intl_wa_digits = d
        any_wa_digits = wa_digits or intl_wa_digits

        # Priority 1: Direct 1-Tap Email (pre-filled subject + body!)
        if direct_email:
            subj_txt = f"Quick website idea for {name}" if language == "english" else f"Website idea — {name}"
            u_mail = html.escape(_mailto_url(direct_email, subj_txt, full_msg), quote=True)
            btn_parts.append(
                f"<a href='{u_mail}' style='display:inline-block;background:#ea4335;color:#fff;padding:10px 14px;"
                f"border-radius:8px;text-decoration:none;font-weight:bold;margin:0 6px 6px 0;'>📧 1-Tap Send Email</a>"
            )
        # Priority 2: Direct 1-Tap WhatsApp (pre-filled message — PK or International!)
        if any_wa_digits and status in ("cloud_queued", "fallback_emailed", "dry_run"):
            u_full = html.escape(_wa_url(any_wa_digits, full_msg), quote=True)
            btn_parts.append(
                f"<a href='{u_full}' style='display:inline-block;background:#25D366;color:#fff;padding:10px 14px;"
                f"border-radius:8px;text-decoration:none;font-weight:bold;margin:0 6px 6px 0;'>💬 1-Tap WhatsApp</a>"
            )
        # Priority 3: Direct Instagram profile/DM link
        if instagram:
            safe_ig = html.escape(instagram, quote=True)
            btn_parts.append(
                f"<a href='{safe_ig}' style='display:inline-block;background:#E1306C;color:#fff;padding:10px 14px;"
                f"border-radius:8px;text-decoration:none;font-weight:bold;margin:0 6px 6px 0;'>📸 Direct Instagram</a>"
            )
        # Fallback / secondary reference link
        if channel == "web_job" and (source_url or place_url):
            safe_post = html.escape(source_url or place_url, quote=True)
            btn_parts.append(
                f"<a href='{safe_post}' style='display:inline-block;background:#64748b;color:#fff;padding:10px 14px;"
                f"border-radius:8px;text-decoration:none;font-weight:bold;margin:0 6px 6px 0;'>🔗 Source Post</a>"
            )
        elif place_url:
            safe_map = html.escape(place_url, quote=True)
            btn_parts.append(
                f"<a href='{safe_map}' style='display:inline-block;background:#1a73e8;color:#fff;padding:10px 14px;"
                f"border-radius:8px;text-decoration:none;font-weight:bold;margin:0 6px 6px 0;'>📍 Google Maps</a>"
            )
        if btn_parts:
            buttons_html = f"<div style='margin-top:10px;'>{''.join(btn_parts)}</div>"

        maps_meta_parts = []
        if trust_score:
            maps_meta_parts.append(f"<strong>Verified Trust:</strong> {trust_score}/100")
        if city:
            maps_meta_parts.append(f"<strong>Location:</strong> {html.escape(city)}")
        if language:
            maps_meta_parts.append(f"<strong>Lang:</strong> {html.escape(language.upper())}")
        if rating or review_count:
            maps_meta_parts.append(f"<strong>Rating:</strong> {html.escape(str(rating))} ({html.escape(str(review_count))})")
        if address:
            maps_meta_parts.append(f"<strong>Address:</strong> {html.escape(address)}")
        if hours:
            maps_meta_parts.append(f"<strong>Hours:</strong> {html.escape(hours)}")
        maps_meta_html = ""
        if maps_meta_parts:
            maps_meta_html = (
                f"<div style='margin-top:8px;padding:8px 10px;background:#f7fafc;border-radius:6px;"
                f"font-size:12px;color:#2d3748;'>{' &nbsp;|&nbsp; '.join(maps_meta_parts)}</div>"
            )

        demo_html = ""
        if demo:
            safe_demo = html.escape(demo).replace("\n", "<br>")
            demo_html = (
                f"<div style='margin-top:10px;padding:10px;background:#f4f8fb;border-left:3px solid #2b6cb0;"
                f"font-size:13px;color:#1a365d;'><strong>💡 Auto Mini-Demo Concept:</strong><br>{safe_demo}</div>"
            )

        msg_preview = ""
        if m1 or m2:
            msg_preview = (
                f"<div style='margin-top:8px;font-size:13px;color:#333;'>"
                f"<strong>Msg 1:</strong> {html.escape(m1)}<br>"
                f"<strong>Msg 2:</strong> {html.escape(m2)}</div>"
            )

        html_cards.append(
            f"<div style='margin-bottom:16px;padding:14px;border:1px solid #e2e8f0;border-radius:10px;'>"
            f"<div style='font-size:15px;'><strong>{i}. {html.escape(name)}</strong> "
            f"<span style='color:#666;'>({html.escape(cat)})</span> "
            f"<span style='background:{region_color};color:#fff;padding:2px 8px;border-radius:12px;font-size:11px;margin-left:6px;'>{region_tag}</span>"
            f"<span style='background:{badge_color};color:#fff;padding:2px 8px;border-radius:12px;"
            f"font-size:11px;margin-left:4px;'>{html.escape(channel)} · {html.escape(status)}</span></div>"
            f"<div style='font-size:12px;color:#555;margin-top:2px;'>Contact: {html.escape(contact)}</div>"
            f"{maps_meta_html}{msg_preview}{buttons_html}{demo_html}</div>"
        )

    followup_html = ""
    if pending_follow_ups:
        text_lines.append("=== PENDING FOLLOW-UPS TODAY (+3 Days) ===")
        fu_items = []
        for fu in pending_follow_ups:
            fu_name = fu.get("name", "")
            fu_cat = fu.get("category", "")
            fu_contact = fu.get("contact", "")
            fu_ch = fu.get("channel", "")
            fu_wa_digits = _resolve_wa_phone(fu_contact) if fu_ch == "whatsapp" else ""
            days_ago = _calc_days_ago(fu.get("timestamp", ""), default=3)
            try:
                bump = follow_up_msg_fn(fu_name, fu_cat, days_ago=days_ago)
            except TypeError:
                bump = follow_up_msg_fn(fu_name, fu_cat)
            text_lines.append(f"- {fu_name} ({fu_contact})")
            link_btn = ""
            if fu_ch == "whatsapp" and fu_wa_digits:
                fu_url = _wa_url(fu_wa_digits, bump)
                fu_url_esc = html.escape(fu_url, quote=True)
                text_lines.append(f"  Bump Link: {fu_url}")
                link_btn = (
                    f" <a href='{fu_url_esc}' style='background:#ed8936;color:#fff;padding:4px 10px;"
                    f"border-radius:5px;text-decoration:none;font-size:12px;'>Send Polite Bump</a>"
                )
            fu_items.append(
                f"<li style='margin-bottom:8px;'><strong>{html.escape(fu_name)}</strong> "
                f"({html.escape(fu_cat)}) — {html.escape(fu_contact)}{link_btn}</li>"
            )
        followup_html = (
            f"<div style='margin-top:20px;padding:14px;background:#fffaf0;border:1px solid #fbd38d;border-radius:10px;'>"
            f"<h3 style='margin:0 0 8px 0;color:#9c4221;'>⏰ Pending Follow-Ups Today (+3 Days)</h3>"
            f"<ul style='margin:0;padding-left:18px;font-size:13px;'>{''.join(fu_items)}</ul></div>"
        )

    html_body = (
        f"<div style='font-family:Arial,sans-serif;max-width:640px;margin:auto;color:#222;'>"
        f"<h2 style='margin-bottom:4px;'>🚀 Karachi Lead Bot — Daily Dispatch Digest</h2>"
        f"<p style='margin-top:0;color:#555;font-size:13px;'>"
        f"Mode: <strong>{html.escape(mode.upper())}</strong> {'(DRY RUN)' if dry_run else ''} | "
        f"{html.escape(summary_text)}</p>"
        f"{''.join(html_cards) if html_cards else '<p>No new leads processed in this run.</p>'}"
        f"{followup_html}</div>"
    )

    subject = f"[Lead Bot] {len(leads_detail)} Lead(s) Ready — {mode.upper()} Digest"
    if dry_run:
        subject = f"[DRY RUN] {subject}"
    return send_status_email(subject=subject, text_body="\n".join(text_lines), html_body=html_body)


def _decode_str(value: str) -> str:
    if not value:
        return ""
    parts = decode_header(value)
    decoded = []
    for text, enc in parts:
        if isinstance(text, bytes):
            decoded.append(text.decode(enc or "utf-8", errors="replace"))
        else:
            decoded.append(text)
    return "".join(decoded)


def check_gmail_replies(contacted_emails: List[str], since_hours: int = 24) -> List[Dict[str, str]]:
    addr, pwd = _get_creds()
    if not is_email_configured() or not contacted_emails:
        return []
    targets = {e.lower().strip() for e in contacted_emails if e and "@" in e}
    if not targets:
        return []

    replies = []
    mail = None
    try:
        since_date = (now_pkt() - timedelta(hours=since_hours)).strftime("%d-%b-%Y")
        mail = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=20)
        mail.login(addr, pwd)
        mail.select("INBOX")
        _, data = mail.search(None, f'(SINCE "{since_date}")')
        ids = data[0].split()[-100:]
        for msg_id in ids:
            _, msg_data = mail.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            raw = msg_data[0][1] if msg_data and msg_data[0] else b""
            hdr = email.message_from_bytes(raw)
            sender = _decode_str(hdr.get("From", ""))
            sender_low = sender.lower()
            if any(t in sender_low for t in targets):
                replies.append(
                    {
                        "from": sender,
                        "subject": _decode_str(hdr.get("Subject", "")),
                        "date": hdr.get("Date", ""),
                    }
                )
    except Exception as exc:
        print(f"[IMAP Warning] Reply check failed: {exc}")
    finally:
        if mail is not None:
            try:
                mail.close()
            except Exception:
                pass
            try:
                mail.logout()
            except Exception:
                pass
    return replies
