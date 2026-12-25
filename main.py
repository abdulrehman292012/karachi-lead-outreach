"""
Dual-Mode Daily Orchestrator for Karachi Lead Generation & Smart Client Outreach.
  - Mode A (Cloud / GitHub Actions): Scrapes 5 no-website Karachi leads, writes human
    Hinglish 2-part pitches + 3-line mini-demo concepts, emails email-only leads via
    Gmail SMTP, and sends Abdul Rehman a 1-Tap WhatsApp Dispatch Digest + Follow-Ups.
  - Mode B (Local / Wireless ADB or USB): Sends 2-part WhatsApp messages hands-free
    on home Wi-Fi (5-8s gap between Msg 1 & Msg 2), falling back to clickable wa.me
    links in Gmail whenever the phone is away, offline, or locked.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

import adb_whatsapp
import ai_writer
import email_sender
import scraper
import storage

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# Configurable daily lead target across Pakistan (safe default: 6; can bump to 10 later)
DAILY_LEAD_LIMIT = 6


def check_business_hours() -> Tuple[bool, str]:
    """
    Guard enforcing active Karachi business hours (PKT / UTC+5):
      Slot 1: 11:30 AM - 2:00 PM PKT
      Slot 2: 5:00 PM - 8:30 PM PKT
    """
    return adb_whatsapp.is_within_karachi_business_hours()


def _detect_mode(requested: str) -> str:
    if requested in ("cloud", "local"):
        return requested
    env_mode = os.getenv("OUTREACH_MODE", "auto").strip().lower()
    if env_mode in ("cloud", "local"):
        return env_mode
    if os.getenv("GITHUB_ACTIONS", "").lower() == "true":
        return "cloud"
    return "local"


def _notify_both(title: str, body: str, adb_serial: Optional[str]) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {title} — {body}")
    if adb_serial:
        adb_whatsapp.post_phone_notification(title, body, serial=adb_serial)


def run_reply_check(adb_serial: Optional[str]) -> None:
    print("\n--- Checking for Client Replies ---")
    contacted = storage.get_contacted_contacts()
    email_targets = [c["contact"] for c in contacted if c["channel"] == "email" and "@" in c["contact"]]
    gmail_replies = email_sender.check_gmail_replies(email_targets, since_hours=24)
    wa_notifs = adb_whatsapp.check_whatsapp_notifications(serial=adb_serial) if adb_serial else []

    if not gmail_replies and not wa_notifs:
        print("No new replies detected right now.")
        return

    lines = ["Client Reply Alert:"]
    for r in gmail_replies:
        lines.append(f"- [Email] {r['from']} | {r['subject']}")
        storage.mark_replied_by_contact(r["from"])
    for w in wa_notifs:
        lines.append(f"- [WhatsApp] {w}")

    summary = "\n".join(lines)
    print(summary)
    if adb_serial:
        adb_whatsapp.post_phone_notification(
            f"Lead Bot: {len(gmail_replies) + len(wa_notifs)} Reply Alert(s)",
            summary.replace("\n", " | ")[:200],
            serial=adb_serial,
        )
    if email_sender.is_email_configured():
        email_sender.send_status_email(
            subject=f"[Lead Bot] {len(gmail_replies) + len(wa_notifs)} Client Reply Alert(s)",
            text_body=summary,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Karachi Dual-Mode Lead Gen & Outreach")
    parser.add_argument("--mode", choices=["auto", "cloud", "local"], default="auto", help="Run mode")
    parser.add_argument("--dry-run", action="store_true", help="Do not send real WhatsApp/Emails")
    parser.add_argument("--force", action="store_true", help="Ignore Karachi business hours guard")
    parser.add_argument("--no-delay", action="store_true", help="Skip 2-5 min delay between leads")
    parser.add_argument("--limit", type=int, default=DAILY_LEAD_LIMIT, help="Number of daily leads to find (default: 6)")
    parser.add_argument("--pair", nargs=2, metavar=("IP:PORT", "CODE"), help="Pair Android Wireless Debugging")
    parser.add_argument("--connect", metavar="IP:PORT", help="Connect Android Wireless Debugging")
    parser.add_argument("--test-adb", action="store_true", help="Test USB/Wireless ADB connection")
    parser.add_argument("--test-email", action="store_true", help="Test Gmail SMTP alert")
    parser.add_argument("--test-ai", action="store_true", help="Test Gemini 2-part Hinglish writer + demo concept")
    parser.add_argument("--check-replies", action="store_true", help="Only check client replies")
    args = parser.parse_args()

    storage.init_db()

    if args.pair:
        ok, msg = adb_whatsapp.pair_wireless(args.pair[0], args.pair[1])
        print(f"Wireless Pair: {'OK' if ok else 'FAILED'} | {msg}")
        return 0 if ok else 1

    if args.connect:
        ok, msg = adb_whatsapp.connect_wireless(args.connect)
        print(f"Wireless Connect: {'OK' if ok else 'FAILED'} | {msg}")
        return 0 if ok else 1

    if args.test_adb:
        ok, serial, msg = adb_whatsapp.check_device()
        print(f"ADB Status: {'OK' if ok else 'NOT READY'} | {msg}")
        if ok and serial:
            posted = adb_whatsapp.post_phone_notification(
                "Karachi Lead Bot Ready!",
                "Your Android phone is connected (USB/Wireless) for WhatsApp outreach.",
                serial=serial,
            )
            print(f"Phone notification sent: {posted}")
            print(f"Screen unlocked: {adb_whatsapp.is_screen_unlocked(serial)}")
        return 0 if ok else 1

    if args.test_email:
        ok, msg = email_sender.send_status_email(
            subject="[Lead Bot] Test Alert — Gmail Connected!",
            text_body="Assalam-o-Alaikum Abdul Rehman! Gmail SMTP is working properly.",
        )
        print(f"Email Status: {'OK' if ok else 'FAILED'} | {msg}")
        return 0 if ok else 1

    if args.test_ai:
        pkg = ai_writer.generate_lead_package(
            business_name="Smile Care Dental Clinic",
            category="Dental Clinic",
            rating="4.8",
            review_count="86 reviews",
            reviews=[
                "Dr. Ayesha is very gentle and explains everything patiently.",
                "Very clean clinic in Clifton, zero wait time.",
            ],
        )
        print("Message 1:\n" + pkg["msg_part1"])
        print("\n[Wait 5-8 seconds]\n")
        print("Message 2:\n" + pkg["msg_part2"])
        print("\nAuto Mini-Demo Concept:\n" + pkg["demo_concept"])
        return 0

    mode = _detect_mode(args.mode)
    dry_run = args.dry_run or os.getenv("DRY_RUN", "false").lower() == "true"

    adb_ok, adb_serial, adb_msg = (False, None, "Cloud mode (ADB skipped)")
    if mode == "local":
        adb_ok, adb_serial, adb_msg = adb_whatsapp.check_device()
    print(f"Mode: {mode.upper()} | ADB: {'CONNECTED' if adb_ok else 'OFFLINE'} — {adb_msg}")

    if args.check_replies:
        run_reply_check(adb_serial if adb_ok else None)
        return 0

    # Strict Karachi PKT working hours guard
    in_hours, hours_msg = check_business_hours()
    print(f"Karachi Hours Check: {hours_msg}")
    if not dry_run and not args.force and not in_hours:
        msg = f"Paused — {hours_msg}. Run inside 11:30 AM-2:00 PM or 5:00 PM-8:30 PM PKT (or pass --force)."
        _notify_both("Lead Bot Waiting for PKT Hours", msg, adb_serial if adb_ok else None)
        if email_sender.is_email_configured():
            email_sender.send_status_email(
                subject="[Lead Bot] Paused — Outside Karachi Business Hours",
                text_body=msg,
            )
        return 0

    categories = scraper.build_daily_targets(limit=max(1, min(args.limit, 15)))
    min_delay = int(os.getenv("MIN_DELAY_SEC", "120"))
    max_delay = int(os.getenv("MAX_DELAY_SEC", "300"))

    run_id = storage.start_run(mode=mode)
    leads_detail: List[Dict[str, Any]] = []
    counts = {
        "found": 0,
        "whatsapp_sent": 0,
        "email_sent": 0,
        "fallback_emailed": 0,
        "skipped": 0,
        "errors": 0,
    }

    _notify_both(
        f"Pakistan Lead Bot Started ({mode.upper()})",
        f"Finding {len(categories)} businesses across Pakistan without websites ({'DRY RUN' if dry_run else 'LIVE'}).",
        adb_serial if adb_ok else None,
    )

    for idx, item in enumerate(categories, start=1):
        category = item["category"]
        city = item.get("city", "Pakistan")
        query = item["query"]
        print(f"\n=== [{idx}/{len(categories)}] {category} ({city}) ===")
        try:
            lead = scraper.find_lead_for_category(
                query=query,
                category=category,
                city=city,
                is_duplicate_fn=storage.is_duplicate,
            )
            if not lead:
                counts["skipped"] += 1
                _notify_both(
                    f"Lead {idx}/{len(categories)} Skipped",
                    f"No new no-website lead found for {category} in {city}.",
                    adb_serial if adb_ok else None,
                )
                continue

            counts["found"] += 1
            bname = lead["name"]
            raw_phone = lead.get("phone", "")
            wa_phone = adb_whatsapp.normalize_pk_phone(raw_phone)
            b_email = lead.get("email", "")

            # Strict pre-AI & pre-send anti-duplicate lock
            if storage.is_duplicate(bname, wa_phone or raw_phone or b_email, lead.get("place_url", "")):
                counts["skipped"] += 1
                print(f"[Anti-Duplicate] Skipping already-contacted business: {bname}")
                continue

            reviews = lead.get("reviews", [])
            reviews_summary = ai_writer.summarize_reviews(reviews)

            pkg = ai_writer.generate_lead_package(
                business_name=bname,
                category=category,
                city=city,
                rating=lead.get("rating", ""),
                review_count=lead.get("review_count", ""),
                reviews=reviews,
            )
            msg1 = pkg["msg_part1"]
            msg2 = pkg["msg_part2"]
            demo_concept = pkg["demo_concept"]

            # Priority 1: WhatsApp / Pakistani mobile number
            if wa_phone:
                # Mode A (Cloud) -> always queue as 1-tap WhatsApp links in Gmail digest
                if mode == "cloud":
                    status = "dry_run" if dry_run else "cloud_queued"
                    counts["fallback_emailed"] += 1
                    storage.log_lead(
                        name=bname,
                        category=category,
                        channel="whatsapp",
                        contact=wa_phone,
                        reviews_summary=reviews_summary,
                        msg_part1=msg1,
                        msg_part2=msg2,
                        demo_concept=demo_concept,
                        status=status,
                        place_url=lead.get("place_url", ""),
                        rating=lead.get("rating", ""),
                        review_count=lead.get("review_count", ""),
                    )
                    leads_detail.append(
                        {
                            "name": bname,
                            "category": category,
                            "channel": "whatsapp",
                            "contact": wa_phone,
                            "status": status,
                            "msg_part1": msg1,
                            "msg_part2": msg2,
                            "demo_concept": demo_concept,
                        }
                    )
                    print(f"Cloud Mode: queued 1-tap WhatsApp links for {bname} (+{wa_phone})")
                    continue

                # Mode B (Local ADB — Wireless or USB)
                wa_res = adb_whatsapp.send_whatsapp_sequence(
                    wa_phone,
                    msg1,
                    msg2,
                    serial=adb_serial if adb_ok else None,
                    dry_run=dry_run,
                    ignore_hours=args.force,
                )
                status = wa_res["status"]

                if status in ("sent", "dry_run"):
                    counts["whatsapp_sent"] += 1
                    storage.log_lead(
                        name=bname,
                        category=category,
                        channel="whatsapp",
                        contact=wa_phone,
                        reviews_summary=reviews_summary,
                        msg_part1=msg1,
                        msg_part2=msg2,
                        demo_concept=demo_concept,
                        status=status,
                        place_url=lead.get("place_url", ""),
                        rating=lead.get("rating", ""),
                        review_count=lead.get("review_count", ""),
                    )
                    leads_detail.append(
                        {
                            "name": bname,
                            "category": category,
                            "channel": "whatsapp",
                            "contact": wa_phone,
                            "status": status,
                            "msg_part1": msg1,
                            "msg_part2": msg2,
                            "demo_concept": demo_concept,
                        }
                    )
                    _notify_both(
                        f"Lead {idx}/{len(categories)} WhatsApp",
                        f"{'[DRY RUN] ' if dry_run else ''}Sent 2-part WA to {bname} (+{wa_phone})",
                        adb_serial if adb_ok else None,
                    )
                    if not dry_run and not args.no_delay and idx < len(categories):
                        wait_s = random.randint(min_delay, max(min_delay, max_delay))
                        print(f"Safety delay: waiting {wait_s}s before next lead...")
                        time.sleep(wait_s)
                    continue

                if status == "not_on_whatsapp":
                    print(f"{bname} (+{wa_phone}) is NOT on WhatsApp. Checking email fallback...")
                elif status in ("disconnected", "locked", "outside_hours"):
                    counts["fallback_emailed"] += 1
                    storage.log_lead(
                        name=bname,
                        category=category,
                        channel="whatsapp",
                        contact=wa_phone,
                        reviews_summary=reviews_summary,
                        msg_part1=msg1,
                        msg_part2=msg2,
                        demo_concept=demo_concept,
                        status="fallback_emailed",
                        place_url=lead.get("place_url", ""),
                        rating=lead.get("rating", ""),
                        review_count=lead.get("review_count", ""),
                        error=wa_res["detail"],
                    )
                    leads_detail.append(
                        {
                            "name": bname,
                            "category": category,
                            "channel": "whatsapp",
                            "contact": wa_phone,
                            "status": "fallback_emailed",
                            "msg_part1": msg1,
                            "msg_part2": msg2,
                            "demo_concept": demo_concept,
                        }
                    )
                    print(f"ADB {status} — saved 1-tap wa.me links for {bname} (+{wa_phone})")
                    continue
                else:
                    counts["errors"] += 1
                    storage.log_lead(
                        name=bname,
                        category=category,
                        channel="whatsapp",
                        contact=wa_phone,
                        reviews_summary=reviews_summary,
                        msg_part1=msg1,
                        msg_part2=msg2,
                        demo_concept=demo_concept,
                        status="error",
                        place_url=lead.get("place_url", ""),
                        rating=lead.get("rating", ""),
                        review_count=lead.get("review_count", ""),
                        error=wa_res["detail"],
                    )
                    continue

            # Priority 2: Email-only lead via Gmail SMTP
            if b_email:
                subj = ai_writer.build_email_subject(bname, category)
                full_email = f"{msg1}\n\n{msg2}"
                ok_em, detail_em = email_sender.send_outreach_email(
                    b_email, subj, full_email, dry_run=dry_run
                )
                status = ("dry_run" if dry_run else "sent") if ok_em else "error"
                if ok_em:
                    counts["email_sent"] += 1
                else:
                    counts["errors"] += 1
                storage.log_lead(
                    name=bname,
                    category=category,
                    channel="email",
                    contact=b_email,
                    reviews_summary=reviews_summary,
                    msg_part1=msg1,
                    msg_part2=msg2,
                    demo_concept=demo_concept,
                    status=status,
                    place_url=lead.get("place_url", ""),
                    rating=lead.get("rating", ""),
                    review_count=lead.get("review_count", ""),
                    error="" if ok_em else detail_em,
                )
                leads_detail.append(
                    {
                        "name": bname,
                        "category": category,
                        "channel": "email",
                        "contact": b_email,
                        "status": status,
                        "msg_part1": msg1,
                        "msg_part2": msg2,
                        "demo_concept": demo_concept,
                    }
                )
                _notify_both(
                    f"Lead {idx}/{len(categories)} Email",
                    f"Sent Email to {bname} ({b_email})",
                    adb_serial if adb_ok else None,
                )
                continue

            # Neither WhatsApp mobile nor email found
            counts["skipped"] += 1
            storage.log_lead(
                name=bname,
                category=category,
                channel="none",
                contact=raw_phone,
                reviews_summary=reviews_summary,
                msg_part1=msg1,
                msg_part2=msg2,
                demo_concept=demo_concept,
                status="skipped",
                place_url=lead.get("place_url", ""),
                rating=lead.get("rating", ""),
                review_count=lead.get("review_count", ""),
                error="Landline or no WhatsApp/email contact",
            )
            print(f"Skipped {bname} (landline/no WA or email: {raw_phone})")

        except Exception as exc:
            counts["errors"] += 1
            print(f"Lead {idx}/{len(categories)} ({category}) ERROR: {exc}")

    summary_text = (
        f"Found: {counts['found']}/{len(categories)} | "
        f"WA Sent (ADB): {counts['whatsapp_sent']} | "
        f"1-Tap WA Links: {counts['fallback_emailed']} | "
        f"Email Sent: {counts['email_sent']} | "
        f"Skipped: {counts['skipped']} | "
        f"Errors: {counts['errors']}"
    )
    storage.finish_run(
        run_id,
        total_found=counts["found"],
        whatsapp_sent=counts["whatsapp_sent"],
        email_sent=counts["email_sent"],
        fallback_emailed=counts["fallback_emailed"],
        skipped=counts["skipped"],
        errors=counts["errors"],
        summary=summary_text,
    )

    _notify_both("Daily Outreach Complete!", summary_text, adb_serial if adb_ok else None)

    pending_follow_ups = storage.get_pending_follow_ups()
    if email_sender.is_email_configured():
        email_sender.send_daily_digest_email(
            mode=mode,
            dry_run=dry_run,
            summary_text=summary_text,
            leads_detail=leads_detail,
            pending_follow_ups=pending_follow_ups,
            follow_up_msg_fn=ai_writer.build_follow_up_message,
        )

    run_reply_check(adb_serial if adb_ok else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
