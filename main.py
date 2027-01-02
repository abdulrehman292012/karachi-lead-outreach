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
from email.utils import parseaddr
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

import ai_writer
import email_sender
import job_finder
import scraper
import storage
import supabase_sync
from utils import is_within_karachi_business_hours, normalize_pk_phone, now_pkt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# Configurable daily lead target across Pakistan (safe default: 6; can bump to 10 later)
DAILY_LEAD_LIMIT = 6


def _get_adb_module():
    """Lazy-import adb_whatsapp only when Local ADB mode or ADB CLI flags are used."""
    import adb_whatsapp

    return adb_whatsapp


def check_business_hours() -> Tuple[bool, str]:
    """
    Guard enforcing active Karachi business hours (PKT / UTC+5):
      Slot 1: 11:30 AM - 2:00 PM PKT
      Slot 2: 5:00 PM - 8:30 PM PKT
    """
    return is_within_karachi_business_hours()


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
    print(f"[{now_pkt().strftime('%H:%M:%S')}] {title} — {body}")
    if adb_serial:
        _get_adb_module().post_phone_notification(title, body, serial=adb_serial)


def run_reply_check(adb_serial: Optional[str]) -> None:
    print("\n--- Checking for Client Replies ---")
    contacted = storage.get_contacted_contacts()
    email_targets = [c["contact"] for c in contacted if c["channel"] == "email" and "@" in c["contact"]]
    gmail_replies = email_sender.check_gmail_replies(email_targets, since_hours=24)
    wa_notifs = _get_adb_module().check_whatsapp_notifications(serial=adb_serial) if adb_serial else []

    if not gmail_replies and not wa_notifs:
        print("No new replies detected right now.")
        return

    lines = ["Client Reply Alert:"]
    for r in gmail_replies:
        lines.append(f"- [Email] {r['from']} | {r['subject']}")
        bare_email = parseaddr(r["from"])[1].strip() or r["from"].strip()
        storage.mark_replied_by_contact(bare_email)
    for w in wa_notifs:
        lines.append(f"- [WhatsApp] {w}")

    summary = "\n".join(lines)
    print(summary)
    if adb_serial:
        _get_adb_module().post_phone_notification(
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
    parser.add_argument("--region", choices=["mixed", "pakistan", "international"], default=os.getenv("TARGET_REGION", "mixed"), help="Target region: mixed (PK+INTL), pakistan, or international")
    parser.add_argument("--jobs", type=int, default=int(os.getenv("DAILY_WEB_JOBS", "3")), help="Max verified internet website-request posts to include")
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
        adb_mod = _get_adb_module()
        ok, msg = adb_mod.pair_wireless(args.pair[0], args.pair[1])
        print(f"Wireless Pair: {'OK' if ok else 'FAILED'} | {msg}")
        return 0 if ok else 1

    if args.connect:
        adb_mod = _get_adb_module()
        ok, msg = adb_mod.connect_wireless(args.connect)
        print(f"Wireless Connect: {'OK' if ok else 'FAILED'} | {msg}")
        return 0 if ok else 1

    if args.test_adb:
        adb_mod = _get_adb_module()
        ok, serial, msg = adb_mod.check_device()
        print(f"ADB Status: {'OK' if ok else 'NOT READY'} | {msg}")
        if ok and serial:
            posted = adb_mod.post_phone_notification(
                "Karachi Lead Bot Ready!",
                "Your Android phone is connected (USB/Wireless) for WhatsApp outreach.",
                serial=serial,
            )
            print(f"Phone notification sent: {posted}")
            print(f"Screen unlocked: {adb_mod.is_screen_unlocked(serial)}")
        return 0 if ok else 1

    if args.test_email:
        my_name = os.getenv("MY_NAME", "").strip() or "Abdul Rehman"
        ok, msg = email_sender.send_status_email(
            subject="[Lead Bot] Test Alert — Gmail Connected!",
            text_body=f"Assalam-o-Alaikum {my_name}! Gmail SMTP is working properly.",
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

    adb_mod = None
    adb_ok, adb_serial, adb_msg = (False, None, "Cloud mode (ADB skipped)")
    if mode == "local":
        adb_mod = _get_adb_module()
        adb_ok, adb_serial, adb_msg = adb_mod.check_device()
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

    categories = scraper.build_daily_targets(limit=max(1, min(args.limit, 15)), region=args.region)
    min_delay = int(os.getenv("MIN_DELAY_SEC", "120"))
    max_delay = int(os.getenv("MAX_DELAY_SEC", "300"))

    run_id = storage.start_run(mode=mode)
    leads_detail: List[Dict[str, Any]] = []
    counts = {
        "found": 0,
        "whatsapp_sent": 0,
        "cloud_queued": 0,
        "web_jobs": 0,
        "email_sent": 0,
        "fallback_emailed": 0,
        "dry_run": 0,
        "skipped": 0,
        "errors": 0,
    }

    _notify_both(
        f"Global Lead Bot Started ({mode.upper()} · {args.region.upper()})",
        f"Finding {len(categories)} businesses ({args.region}) + up to {args.jobs} verified web job posts ({'DRY RUN' if dry_run else 'LIVE'}).",
        adb_serial if adb_ok else None,
    )

    try:
        scraped_leads = scraper.find_leads_for_targets(
            categories,
            is_duplicate_fn=storage.is_duplicate,
        )
    except Exception as exc:
        print(f"[Scraper ERROR] Batch scrape failed: {exc}")
        scraped_leads = [None] * len(categories)

    # Also find verified public internet requests from people actively wanting a website
    if args.jobs > 0:
        try:
            web_jobs = job_finder.find_verified_web_jobs(storage.is_duplicate, max_total=args.jobs)
            for job in web_jobs:
                j_name = job["name"]
                j_cat = job["category"]
                j_email = job.get("email", "")
                j_ig = job.get("instagram", "")
                j_url = job.get("source_url", "")
                j_trust = int(job.get("trust_score", 0) or 0)
                pkg = ai_writer.generate_lead_package(
                    business_name=j_name,
                    category=j_cat,
                    city=job.get("city", "Remote / International"),
                    rating=job.get("rating", ""),
                    review_count=job.get("review_count", ""),
                    reviews=job.get("reviews", []),
                    language="english",
                    is_job=True,
                )
                status = "dry_run" if dry_run else "cloud_queued"
                counts["found"] += 1
                counts["web_jobs"] += 1
                storage.log_lead(
                    name=j_name,
                    category=j_cat,
                    channel="web_job",
                    contact=j_email or j_ig or j_url,
                    reviews_summary=ai_writer.summarize_reviews(job.get("reviews", [])),
                    msg_part1=pkg["msg_part1"],
                    msg_part2=pkg["msg_part2"],
                    demo_concept=pkg["demo_concept"],
                    status=status,
                    place_url=j_url,
                    city=job.get("city", "Remote / International"),
                    region="international",
                    language="english",
                    address=job.get("address", ""),
                    opening_hours=job.get("opening_hours", ""),
                    instagram=j_ig,
                    source_url=j_url,
                    trust_score=j_trust,
                    rating=job.get("rating", ""),
                    review_count=job.get("review_count", ""),
                )
                j_entry = {
                    "name": j_name,
                    "category": j_cat,
                    "city": job.get("city", "Remote / International"),
                    "region": "international",
                    "language": "english",
                    "address": job.get("address", ""),
                    "opening_hours": job.get("opening_hours", ""),
                    "instagram": j_ig,
                    "source_url": j_url,
                    "place_url": j_url,
                    "trust_score": j_trust,
                    "rating": job.get("rating", ""),
                    "review_count": job.get("review_count", ""),
                    "channel": "web_job",
                    "contact": j_email or j_ig or j_url,
                    "normalized_name": storage.normalize_name(j_name),
                    "normalized_phone": "",
                    "normalized_email": storage.normalize_email(j_email),
                    "status": status,
                    "msg_part1": pkg["msg_part1"],
                    "msg_part2": pkg["msg_part2"],
                    "demo_concept": pkg["demo_concept"],
                }
                leads_detail.append(j_entry)
                if not dry_run and supabase_sync.is_configured():
                    supabase_sync.upsert_lead(j_entry)
                print(f"[Verified Web Job] {j_name} (Trust: {j_trust}/100)")
        except Exception as exc:
            print(f"[JobFinder ERROR] {exc}")

    for idx, (item, lead) in enumerate(zip(categories, scraped_leads), start=1):
        category = item["category"]
        city = item.get("city", "Pakistan")
        region = item.get("region", "pakistan")
        language = item.get("language", "hinglish")
        print(f"\n=== [{idx}/{len(categories)}] {category} ({city} · {region.upper()}) ===")
        try:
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
            wa_phone = normalize_pk_phone(raw_phone) if region == "pakistan" else None
            b_email = lead.get("email", "")
            b_ig = lead.get("instagram", "")
            region = lead.get("region", region)
            language = lead.get("language", language)

            # Strict pre-AI & pre-send anti-duplicate lock (check both phone and email)
            dup_contacts = [c for c in (wa_phone or raw_phone, b_email) if c]
            is_dup = any(
                storage.is_duplicate(bname, c, lead.get("place_url", "")) for c in dup_contacts
            ) if dup_contacts else storage.is_duplicate(bname, None, lead.get("place_url", ""))
            if is_dup:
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
                language=language,
            )
            msg1 = pkg["msg_part1"]
            msg2 = pkg["msg_part2"]
            demo_concept = pkg["demo_concept"]

            # International or Instagram-only leads in Cloud Mode -> queue with English pitch + Email/IG/Maps links
            if mode == "cloud" and (region == "international" or (not wa_phone and b_ig)):
                status = "dry_run" if dry_run else "cloud_queued"
                if dry_run:
                    counts["dry_run"] += 1
                else:
                    counts["cloud_queued"] += 1
                contact_val = b_email or raw_phone or b_ig
                ch_val = "email" if (b_email and not raw_phone) else ("instagram" if (b_ig and not b_email and not raw_phone) else "international")
                storage.log_lead(
                    name=bname,
                    category=category,
                    channel=ch_val,
                    contact=contact_val,
                    reviews_summary=reviews_summary,
                    msg_part1=msg1,
                    msg_part2=msg2,
                    demo_concept=demo_concept,
                    status=status,
                    place_url=lead.get("place_url", ""),
                    city=lead.get("city", city),
                    region=region,
                    language=language,
                    address=lead.get("address", ""),
                    opening_hours=lead.get("opening_hours", ""),
                    instagram=b_ig,
                    source_url=lead.get("source_url", lead.get("place_url", "")),
                    rating=lead.get("rating", ""),
                    review_count=lead.get("review_count", ""),
                )
                intl_entry = {
                    "name": bname,
                    "category": category,
                    "city": lead.get("city", city),
                    "region": region,
                    "language": language,
                    "address": lead.get("address", ""),
                    "opening_hours": lead.get("opening_hours", ""),
                    "instagram": b_ig,
                    "source_url": lead.get("source_url", lead.get("place_url", "")),
                    "place_url": lead.get("place_url", ""),
                    "rating": lead.get("rating", ""),
                    "review_count": lead.get("review_count", ""),
                    "reviews_summary": reviews_summary,
                    "channel": ch_val,
                    "contact": contact_val,
                    "normalized_name": storage.normalize_name(bname),
                    "normalized_phone": storage.normalize_phone(raw_phone),
                    "normalized_email": storage.normalize_email(b_email),
                    "status": status,
                    "msg_part1": msg1,
                    "msg_part2": msg2,
                    "demo_concept": demo_concept,
                }
                leads_detail.append(intl_entry)
                if not dry_run and supabase_sync.is_configured():
                    supabase_sync.upsert_lead(intl_entry)
                print(f"Cloud Mode [{region.upper()}/{language}]: queued {bname} ({contact_val})")
                continue

            # Priority 1: WhatsApp / Pakistani mobile number
            if wa_phone:
                # Mode A (Cloud) -> always queue as 1-tap WhatsApp links in Gmail digest
                if mode == "cloud":
                    status = "dry_run" if dry_run else "cloud_queued"
                    if dry_run:
                        counts["dry_run"] += 1
                    else:
                        counts["cloud_queued"] += 1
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
                        city=lead.get("city", city),
                        address=lead.get("address", ""),
                        opening_hours=lead.get("opening_hours", ""),
                        rating=lead.get("rating", ""),
                        review_count=lead.get("review_count", ""),
                    )
                    detail_entry = {
                        "name": bname,
                        "category": category,
                        "city": lead.get("city", city),
                        "address": lead.get("address", ""),
                        "opening_hours": lead.get("opening_hours", ""),
                        "place_url": lead.get("place_url", ""),
                        "rating": lead.get("rating", ""),
                        "review_count": lead.get("review_count", ""),
                        "reviews_summary": reviews_summary,
                        "channel": "whatsapp",
                        "contact": wa_phone,
                        "normalized_name": storage.normalize_name(bname),
                        "normalized_phone": storage.normalize_phone(wa_phone),
                        "normalized_email": "",
                        "status": status,
                        "msg_part1": msg1,
                        "msg_part2": msg2,
                        "demo_concept": demo_concept,
                    }
                    leads_detail.append(detail_entry)
                    if not dry_run and supabase_sync.is_configured():
                        supabase_sync.upsert_lead(detail_entry)
                    print(f"Cloud Mode: queued 1-tap WhatsApp links for {bname} (+{wa_phone})")
                    continue

                # Mode B (Local ADB — Wireless or USB)
                wa_res = adb_mod.send_whatsapp_sequence(
                    wa_phone,
                    msg1,
                    msg2,
                    serial=adb_serial if adb_ok else None,
                    dry_run=dry_run,
                    ignore_hours=args.force,
                )
                status = wa_res["status"]

                if status in ("sent", "dry_run"):
                    if status == "dry_run":
                        counts["dry_run"] += 1
                    else:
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
                    if dry_run:
                        counts["dry_run"] += 1
                    else:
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
                    f"{'[DRY RUN] ' if dry_run else ''}Sent Email to {bname} ({b_email})",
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

    dry_part = f" | Dry Run: {counts['dry_run']}" if counts["dry_run"] else ""
    summary_text = (
        f"Found: {counts['found']}/{len(categories)} | "
        f"WA Sent (ADB): {counts['whatsapp_sent']} | "
        f"Cloud Queued: {counts['cloud_queued']} | "
        f"Fallback WA Links: {counts['fallback_emailed']} | "
        f"Email Sent: {counts['email_sent']}{dry_part} | "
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
        ok_digest, _ = email_sender.send_daily_digest_email(
            mode=mode,
            dry_run=dry_run,
            summary_text=summary_text,
            leads_detail=leads_detail,
            pending_follow_ups=pending_follow_ups,
            follow_up_msg_fn=ai_writer.build_follow_up_message,
        )
        if ok_digest and not dry_run and pending_follow_ups:
            fu_ids = [fu["id"] for fu in pending_follow_ups if "id" in fu]
            if fu_ids:
                storage.mark_follow_up_sent(fu_ids)

    run_reply_check(adb_serial if adb_ok else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
