"""
Shared pure utilities for Karachi Lead Outreach System.
Decouples timezone/business-hours and Pakistani mobile normalization from ADB.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple

PKT = timezone(timedelta(hours=5))

# Active Karachi business hours: 11:30 AM–2:00 PM or 5:00 PM–8:30 PM PKT
ACTIVE_WINDOWS_PKT = [
    ((11, 30), (14, 0)),
    ((17, 0), (20, 30)),
]


def now_pkt() -> datetime:
    """Return the current timezone-aware datetime in PKT (UTC+5)."""
    return datetime.now(PKT)


def today_pkt() -> date:
    """Return today's date in PKT (UTC+5)."""
    return now_pkt().date()


def normalize_pk_phone(raw: str) -> Optional[str]:
    """
    Normalizes Pakistani mobile numbers to WhatsApp format: 923XXXXXXXXX (12 digits).
    Returns None for Karachi landlines (021-...), toll-free numbers, or invalid inputs.
    """
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None

    # Strip leading international 00
    if digits.startswith("00"):
        digits = digits[2:]

    # Convert 03XXXXXXXXX -> 923XXXXXXXXX
    if digits.startswith("03") and len(digits) == 11:
        digits = "92" + digits[1:]
    # Convert 3XXXXXXXXX -> 923XXXXXXXXX
    elif digits.startswith("3") and len(digits) == 10:
        digits = "92" + digits

    # Must strictly be a Pakistani mobile: 923 + 9 digits = 12 digits
    if re.fullmatch(r"923\d{9}", digits):
        return digits
    return None


def is_within_karachi_business_hours(now: Optional[datetime] = None) -> Tuple[bool, str]:
    """
    Check whether the given (or current) datetime falls inside active Karachi
    business outreach windows (11:30 AM–2:00 PM or 5:00 PM–8:30 PM PKT).
    """
    current = now.astimezone(PKT) if now else now_pkt()
    cur_min = current.hour * 60 + current.minute
    for (sh, sm), (eh, em) in ACTIVE_WINDOWS_PKT:
        if (sh * 60 + sm) <= cur_min <= (eh * 60 + em):
            return True, f"{current.strftime('%I:%M %p PKT')} (active business window)"
    return (
        False,
        f"{current.strftime('%I:%M %p PKT')} is outside active Karachi hours (11:30 AM-2:00 PM or 5:00 PM-8:30 PM PKT)",
    )
