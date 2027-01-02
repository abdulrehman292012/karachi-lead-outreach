"""
SQLite storage for Karachi Lead Outreach System (Dual-Mode).
Tracks msg_part1, msg_part2, demo_concept, follow_up_date (+3 days), and replied status.
Prevents duplicate outreach across both local runs and GitHub Actions cloud runs.
"""
from __future__ import annotations

import os
import re
import sqlite3
from datetime import timedelta
from email.utils import parseaddr
from typing import Any, Dict, List, Optional

from utils import now_pkt, today_pkt

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leads.db")

_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def get_conn(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_type: str) -> None:
    if not _IDENT_RE.fullmatch(table):
        raise ValueError(f"Invalid SQL table identifier: {table!r}")
    if not _IDENT_RE.fullmatch(column):
        raise ValueError(f"Invalid SQL column identifier: {column!r}")
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def init_db(db_path: str = DB_PATH) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                normalized_name TEXT NOT NULL,
                category TEXT NOT NULL,
                city TEXT DEFAULT '',
                region TEXT DEFAULT 'pakistan',
                language TEXT DEFAULT 'hinglish',
                address TEXT DEFAULT '',
                opening_hours TEXT DEFAULT '',
                instagram TEXT DEFAULT '',
                source_url TEXT DEFAULT '',
                trust_score INTEGER DEFAULT 0,
                place_url TEXT,
                channel TEXT,
                contact TEXT,
                normalized_phone TEXT DEFAULT '',
                normalized_email TEXT DEFAULT '',
                rating TEXT,
                review_count TEXT,
                reviews_summary TEXT,
                generated_message TEXT,
                msg_part1 TEXT,
                msg_part2 TEXT,
                demo_concept TEXT,
                follow_up_date TEXT,
                follow_up_sent INTEGER DEFAULT 0,
                replied INTEGER DEFAULT 0,
                status TEXT NOT NULL,
                error TEXT,
                timestamp TEXT NOT NULL
            )
            """
        )
        # Safe migrations for existing leads.db created with older schema
        _ensure_column(conn, "leads", "city", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "region", "TEXT DEFAULT 'pakistan'")
        _ensure_column(conn, "leads", "language", "TEXT DEFAULT 'hinglish'")
        _ensure_column(conn, "leads", "address", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "opening_hours", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "instagram", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "source_url", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "trust_score", "INTEGER DEFAULT 0")
        _ensure_column(conn, "leads", "normalized_phone", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "normalized_email", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "msg_part1", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "msg_part2", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "demo_concept", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "follow_up_date", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "follow_up_sent", "INTEGER DEFAULT 0")
        _ensure_column(conn, "leads", "replied", "INTEGER DEFAULT 0")

        # Backfill normalized_phone / normalized_email for existing rows
        existing = conn.execute(
            "SELECT id, name, contact, normalized_name, normalized_phone, normalized_email FROM leads"
        ).fetchall()
        for r in existing:
            n_name = normalize_name(r["name"])
            n_phone = normalize_phone(r["contact"]) if r["contact"] and "@" not in r["contact"] else ""
            n_email = normalize_email(r["contact"]) if r["contact"] and "@" in r["contact"] else ""
            if (
                r["normalized_name"] != n_name
                or (r["normalized_phone"] or "") != n_phone
                or (r["normalized_email"] or "") != n_email
            ):
                conn.execute(
                    "UPDATE leads SET normalized_name = ?, normalized_phone = ?, normalized_email = ? WHERE id = ?",
                    (n_name, n_phone, n_email, r["id"]),
                )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                mode TEXT DEFAULT 'local',
                total_found INTEGER DEFAULT 0,
                whatsapp_sent INTEGER DEFAULT 0,
                email_sent INTEGER DEFAULT 0,
                fallback_emailed INTEGER DEFAULT 0,
                skipped INTEGER DEFAULT 0,
                errors INTEGER DEFAULT 0,
                summary TEXT
            )
            """
        )
        _ensure_column(conn, "runs", "mode", "TEXT DEFAULT 'local'")

        # Strict UNIQUE partial indexes (anti-duplicate lock at SQLite level)
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_norm_name "
            "ON leads(normalized_name) WHERE normalized_name != ''"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_norm_phone "
            "ON leads(normalized_phone) WHERE normalized_phone != ''"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_leads_norm_email "
            "ON leads(normalized_email) WHERE normalized_email != ''"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_followup ON leads(follow_up_date)")
        conn.commit()


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower()).strip()


def normalize_phone(raw: Optional[str]) -> str:
    """
    Removes '+', spaces, dashes, and any non-digit characters.
    Converts leading '00' -> stripped, leading '0' -> '92...'.

    Note: Unlike `utils.normalize_pk_phone` (which strictly validates Pakistani
    mobiles matching `923\\d{9}` and returns None for landlines), this helper
    also normalizes landline numbers (e.g. 021-... -> 9221...) for storage
    deduplication.
    """
    if not raw or "@" in raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = "92" + digits[1:]
    return digits


def normalize_email(raw: Optional[str]) -> str:
    if not raw or "@" not in raw:
        return ""
    return raw.strip().lower()


def is_duplicate(
    name: str,
    contact: Optional[str] = None,
    place_url: Optional[str] = None,
    db_path: str = DB_PATH,
) -> bool:
    norm_n = normalize_name(name)
    norm_p = normalize_phone(contact)
    norm_e = normalize_email(contact)
    with get_conn(db_path) as conn:
        if norm_n:
            row = conn.execute(
                "SELECT 1 FROM leads WHERE normalized_name = ? "
                "AND status NOT IN ('dry_run', 'error') LIMIT 1",
                (norm_n,),
            ).fetchone()
            if row:
                return True
        if norm_p:
            row = conn.execute(
                "SELECT 1 FROM leads WHERE normalized_phone = ? "
                "AND status NOT IN ('dry_run', 'error') LIMIT 1",
                (norm_p,),
            ).fetchone()
            if row:
                return True
        if norm_e:
            row = conn.execute(
                "SELECT 1 FROM leads WHERE normalized_email = ? "
                "AND status NOT IN ('dry_run', 'error') LIMIT 1",
                (norm_e,),
            ).fetchone()
            if row:
                return True
        if place_url:
            clean_url = place_url.split("?")[0]
            escaped_url = _escape_like(clean_url)
            row = conn.execute(
                "SELECT 1 FROM leads WHERE place_url LIKE ? ESCAPE '\\' "
                "AND status NOT IN ('dry_run', 'error') LIMIT 1",
                (f"{escaped_url}%",),
            ).fetchone()
            if row:
                return True
    return False


def log_lead(
    *,
    name: str,
    category: str,
    channel: str,
    contact: str,
    reviews_summary: str,
    msg_part1: str,
    msg_part2: str,
    demo_concept: str = "",
    status: str,
    place_url: str = "",
    city: str = "",
    region: str = "pakistan",
    language: str = "hinglish",
    address: str = "",
    opening_hours: str = "",
    instagram: str = "",
    source_url: str = "",
    trust_score: int = 0,
    rating: str = "",
    review_count: str = "",
    error: str = "",
    follow_up_days: int = 3,
    db_path: str = DB_PATH,
) -> int:
    combined = f"{msg_part1}\n\n{msg_part2}".strip()
    now = now_pkt()
    follow_up = (
        (now + timedelta(days=follow_up_days)).strftime("%Y-%m-%d")
        if status == "sent"
        else ""
    )
    n_name = normalize_name(name)
    n_phone = normalize_phone(contact)
    n_email = normalize_email(contact)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO leads (
                name, normalized_name, category, city, region, language,
                address, opening_hours, instagram, source_url, trust_score,
                place_url, channel, contact,
                normalized_phone, normalized_email,
                rating, review_count, reviews_summary, generated_message,
                msg_part1, msg_part2, demo_concept, follow_up_date,
                follow_up_sent, replied, status, error, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
            """,
            (
                name.strip(),
                n_name,
                category.strip(),
                (city or "").strip(),
                (region or "pakistan").strip(),
                (language or "hinglish").strip(),
                (address or "").strip(),
                (opening_hours or "").strip(),
                (instagram or "").strip(),
                (source_url or place_url or "").strip(),
                int(trust_score or 0),
                place_url.strip(),
                channel.strip(),
                (contact or "").strip(),
                n_phone,
                n_email,
                str(rating or ""),
                str(review_count or ""),
                reviews_summary.strip(),
                combined,
                msg_part1.strip(),
                msg_part2.strip(),
                demo_concept.strip(),
                follow_up,
                status.strip(),
                (error or "").strip(),
                now.isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
        return int(cur.lastrowid) if cur.rowcount and cur.lastrowid else 0


def get_pending_follow_ups(today_str: Optional[str] = None, db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """
    Returns leads contacted 3+ days ago who have not replied yet and have not
    already received a follow-up.
    """
    target = today_str or today_pkt().strftime("%Y-%m-%d")
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, name, category, channel, contact, follow_up_date, timestamp
              FROM leads
             WHERE follow_up_date != ''
               AND follow_up_date <= ?
               AND COALESCE(replied, 0) = 0
               AND COALESCE(follow_up_sent, 0) = 0
               AND status IN ('sent', 'fallback_emailed', 'cloud_queued')
             ORDER BY follow_up_date ASC
             LIMIT 10
            """,
            (target,),
        ).fetchall()
        return [dict(r) for r in rows]


def mark_follow_up_sent(lead_ids: List[int], db_path: str = DB_PATH) -> int:
    """Marks the given lead IDs as having had their follow-up sent."""
    clean_ids = [int(i) for i in lead_ids if i is not None]
    if not clean_ids:
        return 0
    placeholders = ",".join("?" for _ in clean_ids)
    with get_conn(db_path) as conn:
        cur = conn.execute(
            f"UPDATE leads SET follow_up_sent = 1 WHERE id IN ({placeholders})",
            clean_ids,
        )
        conn.commit()
        return int(cur.rowcount or 0)


def mark_replied_by_contact(contact: str, db_path: str = DB_PATH) -> None:
    if not contact:
        return
    raw = contact.strip()
    if "@" in raw:
        parsed_email = parseaddr(raw)[1].strip().lower()
        target_email = parsed_email or raw.lower()
        with get_conn(db_path) as conn:
            cur = conn.execute(
                "UPDATE leads SET replied = 1 WHERE normalized_email = ?",
                (target_email,),
            )
            if cur.rowcount == 0:
                escaped = _escape_like(target_email)
                conn.execute(
                    "UPDATE leads SET replied = 1 WHERE lower(contact) LIKE ? ESCAPE '\\'",
                    (f"%{escaped}%",),
                )
            conn.commit()
        return

    norm_p = normalize_phone(raw)
    with get_conn(db_path) as conn:
        if norm_p:
            cur = conn.execute(
                "UPDATE leads SET replied = 1 WHERE normalized_phone = ?",
                (norm_p,),
            )
            if cur.rowcount > 0:
                conn.commit()
                return
        escaped = _escape_like(raw.lower())
        conn.execute(
            "UPDATE leads SET replied = 1 WHERE lower(contact) LIKE ? ESCAPE '\\'",
            (f"%{escaped}%",),
        )
        conn.commit()


def start_run(mode: str = "local", db_path: str = DB_PATH) -> int:
    with get_conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO runs (started_at, mode) VALUES (?, ?)",
            (now_pkt().isoformat(timespec="seconds"), mode),
        )
        conn.commit()
        return int(cur.lastrowid)


def finish_run(
    run_id: int,
    *,
    total_found: int,
    whatsapp_sent: int,
    email_sent: int,
    fallback_emailed: int,
    skipped: int,
    errors: int,
    summary: str,
    db_path: str = DB_PATH,
) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            UPDATE runs
               SET finished_at = ?,
                   total_found = ?,
                   whatsapp_sent = ?,
                   email_sent = ?,
                   fallback_emailed = ?,
                   skipped = ?,
                   errors = ?,
                   summary = ?
             WHERE id = ?
            """,
            (
                now_pkt().isoformat(timespec="seconds"),
                total_found,
                whatsapp_sent,
                email_sent,
                fallback_emailed,
                skipped,
                errors,
                summary,
                run_id,
            ),
        )
        conn.commit()


def get_contacted_contacts(db_path: str = DB_PATH) -> List[Dict[str, str]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT name, channel, contact, timestamp FROM leads "
            "WHERE status IN ('sent', 'fallback_emailed', 'cloud_queued') AND contact != '' "
            "ORDER BY id DESC LIMIT 100"
        ).fetchall()
        return [dict(r) for r in rows]
