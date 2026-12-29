"""
Zero-dependency Supabase REST sync helper (optional cloud backend).
Activates automatically when SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are set
in .env or GitHub Actions Secrets. Never breaks local/SQLite mode if unset.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple


def _get_config() -> Tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    return url, key


def is_configured() -> bool:
    url, key = _get_config()
    return bool(url and key and url.startswith("https://"))


def _request(
    method: str,
    path: str,
    *,
    payload: Any = None,
    prefer: str = "return=representation",
    timeout: int = 15,
) -> Tuple[bool, Any]:
    url, key = _get_config()
    if not is_configured():
        return False, "Supabase not configured"
    full_url = f"{url}/rest/v1/{path.lstrip('/')}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": prefer,
    }
    req = urllib.request.Request(full_url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            return True, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:300]
        return False, f"HTTP {exc.code}: {err_body}"
    except Exception as exc:
        return False, str(exc)


def upsert_lead(lead: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Mirrors a single lead record into Supabase `public.leads`.
    """
    if not is_configured():
        return False, "Supabase not configured"
    row = {
        "name": lead.get("name", ""),
        "normalized_name": lead.get("normalized_name", ""),
        "category": lead.get("category", ""),
        "city": lead.get("city", ""),
        "address": lead.get("address", ""),
        "opening_hours": lead.get("opening_hours", ""),
        "place_url": lead.get("place_url", ""),
        "channel": lead.get("channel", ""),
        "contact": lead.get("contact", ""),
        "normalized_phone": lead.get("normalized_phone", ""),
        "normalized_email": lead.get("normalized_email", ""),
        "rating": str(lead.get("rating", "") or ""),
        "review_count": str(lead.get("review_count", "") or ""),
        "reviews_summary": lead.get("reviews_summary", ""),
        "generated_message": lead.get("generated_message", ""),
        "msg_part1": lead.get("msg_part1", ""),
        "msg_part2": lead.get("msg_part2", ""),
        "demo_concept": lead.get("demo_concept", ""),
        "follow_up_date": lead.get("follow_up_date", ""),
        "follow_up_sent": int(lead.get("follow_up_sent", 0) or 0),
        "replied": int(lead.get("replied", 0) or 0),
        "status": lead.get("status", "cloud_queued"),
        "error": lead.get("error", ""),
    }
    ok, res = _request(
        "POST",
        "leads?on_conflict=normalized_name",
        payload=row,
        prefer="resolution=merge-duplicates,return=minimal",
    )
    if ok:
        return True, "Synced to Supabase"
    return False, str(res)


def sync_all_from_sqlite(db_path: str) -> Dict[str, Any]:
    """
    One-click push of all non-dry_run leads from local SQLite leads.db into Supabase.
    """
    if not is_configured():
        return {"ok": False, "error": "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env first"}
    import storage

    synced = 0
    errors = 0
    last_err = ""
    with storage.get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM leads WHERE status != 'dry_run' ORDER BY id ASC").fetchall()
    for r in rows:
        ok, msg = upsert_lead(dict(r))
        if ok:
            synced += 1
        else:
            errors += 1
            last_err = msg
    return {"ok": errors == 0, "synced": synced, "errors": errors, "last_error": last_err}
