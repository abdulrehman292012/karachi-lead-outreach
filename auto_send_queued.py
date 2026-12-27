"""
Automatic WhatsApp Queue Dispatcher (ADB — USB or Wireless Debugging).
Takes all `cloud_queued` / `fallback_emailed` leads found by GitHub Actions in leads.db
and sends them automatically via your connected Android phone (2-part human sequence:
Msg 1 -> 5-8s pause -> Msg 2, with random 2-5 min anti-ban gap between leads).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Dict, List, Optional, Tuple

from dotenv import load_dotenv

import adb_whatsapp
import email_sender
import storage

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

REPO = os.getenv("GITHUB_REPO", "abdulrehman292012/karachi-lead-outreach").strip() or "abdulrehman292012/karachi-lead-outreach"
GH_EXE = os.getenv("GH_EXE", "").strip() or shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"


def _atomic_write_bytes(target_path: str, data: bytes) -> None:
    target_dir = os.path.dirname(os.path.abspath(target_path)) or "."
    os.makedirs(target_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".leads_tmp_", suffix=".db", dir=target_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def _fetch_remote_db() -> Optional[Tuple[bytes, str]]:
    """Fetches latest leads.db bytes and blob SHA from GitHub."""
    res = subprocess.run(
        [GH_EXE, "api", f"repos/{REPO}/contents/leads.db"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return None
    meta = json.loads(res.stdout)
    sha = (meta.get("sha") or "").strip()
    content_b64 = meta.get("content") or ""
    if not sha or not content_b64:
        return None
    raw = base64.b64decode("".join(content_b64.split()))
    return raw, sha


def sync_db_from_github(db_path: str = storage.DB_PATH) -> bool:
    if not os.path.exists(GH_EXE):
        return False
    try:
        fetched = _fetch_remote_db()
        if fetched:
            raw, _ = fetched
            _atomic_write_bytes(db_path, raw)
            print("[Sync] Downloaded latest leads.db from GitHub.")
            return True
    except Exception as exc:
        print(f"[Sync Warning] Could not pull leads.db from GitHub: {exc}")
    return False


def _apply_status_updates_to_bytes(raw_db: bytes, status_updates: List[Tuple[int, str, str]]) -> bytes:
    """Applies (lead_id, status, error) updates onto a temporary copy of raw_db and returns updated bytes."""
    fd, tmp_db_path = tempfile.mkstemp(prefix=".merge_", suffix=".db")
    os.close(fd)
    try:
        with open(tmp_db_path, "wb") as f:
            f.write(raw_db)
        conn = sqlite3.connect(tmp_db_path)
        try:
            for lead_id, new_status, error in status_updates:
                conn.execute(
                    "UPDATE leads SET status = ?, error = ? WHERE id = ?",
                    (new_status, error, lead_id),
                )
            conn.commit()
        finally:
            conn.close()
        with open(tmp_db_path, "rb") as f:
            return f.read()
    finally:
        try:
            os.remove(tmp_db_path)
        except OSError:
            pass


def push_db_to_github(
    status_updates: Optional[List[Tuple[int, str, str]]] = None,
    db_path: str = storage.DB_PATH,
    message: str = "chore: auto-sync sent leads.db [skip ci]",
    max_retries: int = 3,
) -> bool:
    """
    Safely merges status_updates onto the *latest* remote leads.db (never blindly
    overwriting concurrent cloud leads) and PUTs with optimistic-locking SHA.
    Retries up to max_retries times on HTTP 409 / conflict.
    """
    if not os.path.exists(GH_EXE):
        return False
    updates = list(status_updates or [])
    if not updates:
        return True

    for attempt in range(1, max_retries + 1):
        try:
            fetched = _fetch_remote_db()
            if not fetched:
                print(f"[Sync Warning] Attempt {attempt}/{max_retries}: failed to fetch remote leads.db.")
                continue
            remote_raw, sha = fetched
            merged_raw = _apply_status_updates_to_bytes(remote_raw, updates)
            b64 = base64.b64encode(merged_raw).decode("ascii")
            payload = {"message": message, "content": b64, "sha": sha, "branch": "main"}
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
                json.dump(payload, tf)
                tmp_payload = tf.name
            try:
                put_res = subprocess.run(
                    [GH_EXE, "api", "-X", "PUT", f"repos/{REPO}/contents/leads.db", "--input", tmp_payload],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if put_res.returncode == 0:
                    _atomic_write_bytes(db_path, merged_raw)
                    print("[Sync] Merged and uploaded updated leads.db back to GitHub.")
                    return True
                err_text = (put_res.stderr or "") + (put_res.stdout or "")
                is_conflict = "409" in err_text or "conflict" in err_text.lower() or "does not match" in err_text.lower()
                if is_conflict and attempt < max_retries:
                    print(f"[Sync] Conflict (409) on attempt {attempt}/{max_retries}; re-fetching latest leads.db...")
                    time.sleep(1.5 * attempt)
                    continue
                print(f"[Sync Warning] PUT failed (attempt {attempt}/{max_retries}): {err_text.strip()[:240]}")
                return False
            finally:
                try:
                    os.remove(tmp_payload)
                except OSError:
                    pass
        except Exception as exc:
            print(f"[Sync Warning] Attempt {attempt}/{max_retries} error pushing leads.db: {exc}")
            if attempt < max_retries:
                time.sleep(1.5 * attempt)
    return False


def get_queued_whatsapp_leads(db_path: str = storage.DB_PATH) -> List[Dict]:
    with storage.get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, name, category, contact, msg_part1, msg_part2, status
              FROM leads
             WHERE channel = 'whatsapp'
               AND status IN ('cloud_queued', 'fallback_emailed')
               AND contact != ''
             ORDER BY id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def mark_lead_status(lead_id: int, status: str, error: str = "", db_path: str = storage.DB_PATH) -> None:
    with storage.get_conn(db_path) as conn:
        conn.execute(
            "UPDATE leads SET status = ?, error = ? WHERE id = ?",
            (status, error, lead_id),
        )
        conn.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-send queued WhatsApp leads via ADB")
    parser.add_argument("--force", action="store_true", help="Ignore PKT business hours")
    parser.add_argument("--no-sync", action="store_true", help="Do not pull leads.db from GitHub")
    parser.add_argument("--limit", type=int, default=10, help="Max leads to send in one batch")
    parser.add_argument("--dry-run", action="store_true", help="Preview without tapping Send")
    args = parser.parse_args()

    if not args.no_sync:
        sync_db_from_github()
    storage.init_db()

    queued = get_queued_whatsapp_leads()[: max(1, args.limit)]
    if not queued:
        print("No queued WhatsApp leads waiting to be sent.")
        return 0

    print(f"Found {len(queued)} queued WhatsApp lead(s) ready to auto-send.")

    if not args.dry_run and not args.force:
        ok_hrs, hrs_msg = adb_whatsapp.is_within_karachi_business_hours()
        if not ok_hrs:
            print(f"Paused: {hrs_msg}")
            return 0

    adb_ok, serial, adb_msg = adb_whatsapp.check_device()
    if not args.dry_run and (not adb_ok or not serial):
        print(f"ADB NOT READY: {adb_msg} — keeping leads queued for next auto-retry (no spam draft email).")
        return 0

    min_delay = int(os.getenv("MIN_DELAY_SEC", "120"))
    max_delay = int(os.getenv("MAX_DELAY_SEC", "240"))
    sent_count = 0
    status_updates: List[Tuple[int, str, str]] = []
    report_lines = []

    for i, lead in enumerate(queued, 1):
        name = lead["name"]
        phone = lead["contact"]
        m1 = lead["msg_part1"]
        m2 = lead["msg_part2"]
        print(f"\n[{i}/{len(queued)}] Auto-sending to {name} (+{phone})...")

        res = adb_whatsapp.send_whatsapp_sequence(
            phone,
            m1,
            m2,
            serial=serial if adb_ok else None,
            dry_run=args.dry_run,
            ignore_hours=args.force,
        )
        status = res["status"]
        print(f"  Result: {status} — {res['detail']}")

        if status == "sent":
            sent_count += 1
            mark_lead_status(lead["id"], "sent")
            status_updates.append((lead["id"], "sent", ""))
            adb_whatsapp.post_phone_notification(
                f"Lead {i}/{len(queued)} Sent!",
                f"WhatsApp sent to {name} (+{phone})",
                serial=serial,
            )
            report_lines.append(f"✅ Sent: {name} (+{phone})")
            if i < len(queued):
                wait_s = random.randint(min_delay, max(min_delay, max_delay))
                print(f"  Anti-ban pause: waiting {wait_s}s before next lead...")
                time.sleep(wait_s)
        elif status == "dry_run":
            report_lines.append(f"🧪 [DRY RUN] {name} (+{phone})")
        elif status in ("locked", "disconnected"):
            report_lines.append(f"⏸️ Waiting ({status}): will auto-retry next slot")
            print(f"Phone is {status} — keeping remaining leads queued for next automatic retry (no draft email).")
            break
        elif status == "not_on_whatsapp":
            mark_lead_status(lead["id"], "skipped", "Not on WhatsApp")
            status_updates.append((lead["id"], "skipped", "Not on WhatsApp"))
            report_lines.append(f"⚠️ Not on WhatsApp: {name} (+{phone})")
        else:
            report_lines.append(f"❌ Error ({name}): {res['detail']}")

    summary = f"Auto-dispatch finished: {sent_count}/{len(queued)} sent via WhatsApp ADB."
    print("\n" + summary)
    if status_updates and not args.dry_run and not args.no_sync:
        push_db_to_github(
            status_updates=status_updates,
            message=f"chore: auto-mark {sent_count} WhatsApp lead(s) sent [skip ci]",
        )
    if serial and adb_ok and not args.dry_run:
        adb_whatsapp.post_phone_notification("WhatsApp Auto-Send Done", summary, serial=serial)
    if email_sender.is_email_configured() and sent_count > 0 and not args.dry_run:
        email_sender.send_status_email(
            subject=f"[Lead Bot] Auto-Sent {sent_count}/{len(queued)} WhatsApp Lead(s)!",
            text_body=summary + "\n\n" + "\n".join(report_lines),
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
