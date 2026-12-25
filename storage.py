"""
SQLite storage for Karachi Lead Outreach System (Dual-Mode).
Tracks msg_part1, msg_part2, demo_concept, follow_up_date (+3 days), and replied status.
Prevents duplicate outreach across both local runs and GitHub Actions cloud runs.
"""
from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "leads.db")


def get_conn(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_type: str) -> None:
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
                place_url TEXT,
                channel TEXT,
                contact TEXT,
                rating TEXT,
                review_count TEXT,
                reviews_summary TEXT,
                generated_message TEXT,
                msg_part1 TEXT,
                msg_part2 TEXT,
                demo_concept TEXT,
                follow_up_date TEXT,
                replied INTEGER DEFAULT 0,
                status TEXT NOT NULL,
                error TEXT,
                timestamp TEXT NOT NULL
            )
            """
        )
        # Safe migrations for existing leads.db created with v1 schema
        _ensure_column(conn, "leads", "msg_part1", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "msg_part2", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "demo_concept", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "follow_up_date", "TEXT DEFAULT ''")
        _ensure_column(conn, "leads", "replied", "INTEGER DEFAULT 0")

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

        conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_norm_name ON leads(normalized_name)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_contact ON leads(contact)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_followup ON leads(follow_up_date)")
        conn.commit()


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower()).strip()


def is_duplicate(
    name: str,
    contact: Optional[str] = None,
    place_url: Optional[str] = None,
    db_path: str = DB_PATH,
) -> bool:
    norm = normalize_name(name)
    with get_conn(db_path) as conn:
        if norm:
            row = conn.execute(
                "SELECT 1 FROM leads WHERE normalized_name = ? LIMIT 1", (norm,)
            ).fetchone()
            if row:
                return True
        if contact:
            row = conn.execute(
                "SELECT 1 FROM leads WHERE contact = ? AND contact != '' LIMIT 1",
                (contact.strip(),),
            ).fetchone()
            if row:
                return True
        if place_url:
            clean_url = place_url.split("?")[0]
            row = conn.execute(
                "SELECT 1 FROM leads WHERE place_url LIKE ? LIMIT 1",
                (f"{clean_url}%",),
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
    rating: str = "",
    review_count: str = "",
    error: str = "",
    follow_up_days: int = 3,
    db_path: str = DB_PATH,
) -> int:
    combined = f"{msg_part1}\n\n{msg_part2}".strip()
    now = datetime.now()
    follow_up = (
        (now + timedelta(days=follow_up_days)).strftime("%Y-%m-%d")
        if status in ("sent", "fallback_emailed", "cloud_queued")
        else ""
    )
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO leads (
                name, normalized_name, category, place_url, channel, contact,
                rating, review_count, reviews_summary, generated_message,
                msg_part1, msg_part2, demo_concept, follow_up_date, replied,
                status, error, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (
                name.strip(),
                normalize_name(name),
                category.strip(),
                place_url.strip(),
                channel.strip(),
                (contact or "").strip(),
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
        return int(cur.lastrowid)


def get_pending_follow_ups(today_str: Optional[str] = None, db_path: str = DB_PATH) -> List[Dict[str, Any]]:
    """
    Returns leads contacted 3+ days ago who have not replied yet.
    """
    target = today_str or datetime.now().strftime("%Y-%m-%d")
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, name, category, channel, contact, follow_up_date, timestamp
              FROM leads
             WHERE follow_up_date != ''
               AND follow_up_date <= ?
               AND COALESCE(replied, 0) = 0
               AND status IN ('sent', 'fallback_emailed', 'cloud_queued')
             ORDER BY follow_up_date ASC
             LIMIT 10
            """,
            (target,),
        ).fetchall()
        return [dict(r) for r in rows]


def mark_replied_by_contact(contact: str, db_path: str = DB_PATH) -> None:
    if not contact:
        return
    with get_conn(db_path) as conn:
        conn.execute(
            "UPDATE leads SET replied = 1 WHERE lower(contact) LIKE ?",
            (f"%{contact.lower().strip()}%",),
        )
        conn.commit()


def start_run(mode: str = "local", db_path: str = DB_PATH) -> int:
    with get_conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO runs (started_at, mode) VALUES (?, ?)",
            (datetime.now().isoformat(timespec="seconds"), mode),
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
                datetime.now().isoformat(timespec="seconds"),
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
            "WHERE status IN ('sent', 'dry_run', 'fallback_emailed', 'cloud_queued') AND contact != '' "
            "ORDER BY id DESC LIMIT 100"
        ).fetchall()
        return [dict(r) for r in rows]
