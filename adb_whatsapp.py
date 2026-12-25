"""
ADB Android WhatsApp automation + live on-phone notifications.
Works with your real WhatsApp / WhatsApp Business over USB or Wireless Debugging.
"""
from __future__ import annotations

import os
import random
import re
import shutil
import subprocess
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

PKT = timezone(timedelta(hours=5))

# Active Karachi business hours: 11:30 AM–2:00 PM or 5:00 PM–8:30 PM PKT
ACTIVE_WINDOWS_PKT = [
    ((11, 30), (14, 0)),
    ((17, 0), (20, 30)),
]


def is_within_karachi_business_hours(now_pkt: Optional[datetime] = None) -> Tuple[bool, str]:
    now = now_pkt.astimezone(PKT) if now_pkt else datetime.now(PKT)
    cur_min = now.hour * 60 + now.minute
    for (sh, sm), (eh, em) in ACTIVE_WINDOWS_PKT:
        if (sh * 60 + sm) <= cur_min <= (eh * 60 + em):
            return True, f"{now.strftime('%I:%M %p PKT')} (active business window)"
    return (
        False,
        f"{now.strftime('%I:%M %p PKT')} is outside active Karachi hours (11:30 AM-2:00 PM or 5:00 PM-8:30 PM PKT)",
    )


DEFAULT_ADB_PATHS = [
    r"C:\Users\PC\AppData\Local\Android\platform-tools\adb.exe",
    r"C:\platform-tools\adb.exe",
]


def find_adb() -> Optional[str]:
    found = shutil.which("adb")
    if found:
        return found
    for path in DEFAULT_ADB_PATHS:
        if os.path.exists(path):
            return path
    return None


def _run_adb(args: List[str], serial: Optional[str] = None, timeout: int = 20) -> Tuple[int, str, str]:
    adb = find_adb()
    if not adb:
        return 127, "", "ADB executable not found"
    cmd = [adb]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return res.returncode, res.stdout.strip(), res.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"ADB command timed out after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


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


def build_wa_link(phone: str, message: str) -> str:
    encoded = urllib.parse.quote(message, safe="")
    return f"https://wa.me/{phone}?text={encoded}"


def check_device(preferred_serial: Optional[str] = None) -> Tuple[bool, Optional[str], str]:
    """
    Checks connected Android devices via ADB (USB or Wireless Debugging).
    If ADB_WIRELESS_TARGET (IP:PORT) is set in .env and no device is active,
    attempts `adb connect` automatically before failing.
    """
    preferred_serial = (preferred_serial or os.getenv("ADB_SERIAL", "")).strip() or None
    wireless_target = os.getenv("ADB_WIRELESS_TARGET", "").strip()

    ok, serial, msg = _scan_devices(preferred_serial)
    if ok:
        return True, serial, msg

    # Try auto-connecting over home Wi-Fi Wireless Debugging
    if wireless_target:
        conn_ok, conn_msg = connect_wireless(wireless_target)
        if conn_ok:
            ok2, serial2, msg2 = _scan_devices(wireless_target)
            if ok2:
                return True, serial2, f"Wireless ADB connected: {serial2}"
        return False, None, f"{msg} | Wireless ({wireless_target}) unreachable: {conn_msg}"

    return False, None, msg


def pair_wireless(ip_port: str, pairing_code: str) -> Tuple[bool, str]:
    """
    One-time pairing for Android Wireless Debugging:
      adb pair <IP>:<PAIR_PORT> <6-digit code>
    """
    rc, out, err = _run_adb(["pair", ip_port.strip(), pairing_code.strip()], timeout=20)
    combined = (out or err).strip()
    ok = rc == 0 and "successfully paired" in combined.lower()
    return ok, combined or f"rc={rc}"


def connect_wireless(ip_port: str) -> Tuple[bool, str]:
    """
    Connects to an already-paired Android phone over Wi-Fi:
      adb connect <IP>:<PORT>
    """
    rc, out, err = _run_adb(["connect", ip_port.strip()], timeout=15)
    combined = (out or err).strip()
    ok = rc == 0 and ("connected to" in combined.lower() or "already connected" in combined.lower())
    return ok, combined or f"rc={rc}"


def _scan_devices(preferred_serial: Optional[str] = None) -> Tuple[bool, Optional[str], str]:
    rc, out, err = _run_adb(["devices", "-l"], timeout=15)
    if rc != 0:
        return False, None, f"ADB error: {err or out}"

    devices = []
    unauthorized = []
    offline = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        if state == "device":
            devices.append(serial)
        elif state == "unauthorized":
            unauthorized.append(serial)
        elif state == "offline":
            offline.append(serial)

    if preferred_serial:
        if preferred_serial in devices:
            return True, preferred_serial, f"Connected to {preferred_serial}"
        return False, None, f"Preferred device '{preferred_serial}' not ready. Found: {devices}"

    if devices:
        return True, devices[0], f"Connected to {devices[0]}"
    if unauthorized:
        return (
            False,
            None,
            f"Phone detected ({unauthorized[0]}) but UNAUTHORIZED! Unlock phone and tap 'Allow USB debugging'.",
        )
    if offline:
        return False, None, f"Phone detected ({offline[0]}) but OFFLINE. Replug USB cable."
    return (
        False,
        None,
        "No Android phone detected. Plug in USB cable and enable Developer Options -> USB Debugging.",
    )


def is_screen_unlocked(serial: str) -> bool:
    rc, out, _ = _run_adb(["shell", "dumpsys", "power"], serial=serial, timeout=10)
    if rc == 0:
        if "mWakefulness=Asleep" in out or "mWakefulness=Dozing" in out:
            return False
    rc2, out2, _ = _run_adb(["shell", "dumpsys", "window"], serial=serial, timeout=10)
    if rc2 == 0:
        if "mDreamingLockscreen=true" in out2 or "isKeyguardShowing=true" in out2:
            return False
        if "mShowingLockscreen=true" in out2:
            return False
    return True


def wake_screen(serial: str) -> None:
    _run_adb(["shell", "input", "keyevent", "224"], serial=serial, timeout=5)
    time.sleep(0.5)


def get_screen_size(serial: str) -> Tuple[int, int]:
    rc, out, _ = _run_adb(["shell", "wm", "size"], serial=serial, timeout=8)
    if rc == 0:
        m = re.search(r"(\d+)x(\d+)", out)
        if m:
            return int(m.group(1)), int(m.group(2))
    return 1080, 2400


def post_phone_notification(title: str, body: str, serial: Optional[str] = None, tag: str = "lead_bot") -> bool:
    """
    Posts a live Android notification on the connected phone.
    """
    if not serial:
        ok, serial, _ = check_device()
        if not ok or not serial:
            return False

    safe_title = title.replace('"', "'").replace("\n", " ")[:60]
    safe_body = body.replace('"', "'").replace("\n", " ")[:220]
    cmd = [
        "shell",
        "cmd",
        "notification",
        "post",
        "-S",
        "bigtext",
        "-t",
        safe_title,
        tag,
        safe_body,
    ]
    rc, _, _ = _run_adb(cmd, serial=serial, timeout=10)
    return rc == 0


def _parse_bounds(bounds_str: str) -> Optional[Tuple[int, int]]:
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str or "")
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def _dump_ui_xml(serial: str) -> Optional[str]:
    remote_path = "/sdcard/wa_ui_dump.xml"
    rc, _, _ = _run_adb(["shell", "uiautomator", "dump", remote_path], serial=serial, timeout=15)
    if rc != 0:
        return None
    rc2, xml_text, _ = _run_adb(["shell", "cat", remote_path], serial=serial, timeout=10)
    if rc2 != 0 or "<hierarchy" not in xml_text:
        return None
    return xml_text


def _find_send_button_coords(xml_text: str) -> Tuple[Optional[Tuple[int, int]], bool]:
    """
    Returns (send_button_center_xy, not_on_whatsapp_flag).
    """
    low = xml_text.lower()
    if "isn't on whatsapp" in low or "is not on whatsapp" in low or "invite to whatsapp" in low:
        return None, True

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None, False

    candidates = []
    for node in root.iter("node"):
        res_id = (node.attrib.get("resource-id") or "").lower()
        desc = (node.attrib.get("content-desc") or "").lower()
        text = (node.attrib.get("text") or "").lower()
        bounds = node.attrib.get("bounds") or ""
        clickable = node.attrib.get("clickable") == "true"

        if res_id.endswith(":id/send") or res_id.endswith(":id/send_btn") or "conversation_entry_action_button" in res_id:
            pt = _parse_bounds(bounds)
            if pt:
                return pt, False
        if (desc == "send" or text == "send") and clickable:
            pt = _parse_bounds(bounds)
            if pt:
                candidates.append(pt)

    if candidates:
        return candidates[-1], False
    return None, False


def send_whatsapp_message(
    phone: str,
    message: str,
    *,
    serial: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, str]:
    """
    Opens WhatsApp chat with prefilled message via wa.me intent and taps Send.
    Returns dict with keys: status ('sent'|'dry_run'|'not_on_whatsapp'|'locked'|'disconnected'|'error'), detail.
    """
    norm_phone = normalize_pk_phone(phone)
    if not norm_phone:
        return {"status": "error", "detail": f"Invalid PK mobile number: {phone}"}

    wa_link = build_wa_link(norm_phone, message)

    if dry_run:
        return {"status": "dry_run", "detail": f"Would send via ADB to {norm_phone} ({wa_link[:60]}...)"}

    ok, detected_serial, msg = check_device(serial)
    if not ok or not detected_serial:
        return {"status": "disconnected", "detail": msg}

    wake_screen(detected_serial)
    if not is_screen_unlocked(detected_serial):
        return {
            "status": "locked",
            "detail": "Phone screen is locked! Please unlock phone so ADB can tap Send.",
        }

    # Open chat via Android VIEW intent
    rc, out, err = _run_adb(
        ["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"'{wa_link}'"],
        serial=detected_serial,
        timeout=15,
    )
    if rc != 0:
        return {"status": "error", "detail": f"Failed to open WhatsApp intent: {err or out}"}

    # Wait for WhatsApp to open and prefill the message box
    time.sleep(4.5)

    xml_text = _dump_ui_xml(detected_serial)
    send_xy = None
    if xml_text:
        send_xy, not_on_wa = _find_send_button_coords(xml_text)
        if not_on_wa:
            # Dismiss dialog safely with BACK
            _run_adb(["shell", "input", "keyevent", "4"], serial=detected_serial, timeout=5)
            return {"status": "not_on_whatsapp", "detail": f"{norm_phone} is not on WhatsApp"}

    if not send_xy:
        # Dynamic fallback based on screen dimensions (bottom-right Send icon)
        w, h = get_screen_size(detected_serial)
        send_xy = (int(w * 0.905), int(h * 0.93))

    x, y = send_xy
    rc_tap, _, err_tap = _run_adb(["shell", "input", "tap", str(x), str(y)], serial=detected_serial, timeout=10)
    if rc_tap != 0:
        return {"status": "error", "detail": f"Tap Send failed at ({x},{y}): {err_tap}"}

    time.sleep(1.5)
    # Return to home screen quietly
    _run_adb(["shell", "input", "keyevent", "3"], serial=detected_serial, timeout=5)
    return {"status": "sent", "detail": f"Tapped Send at ({x},{y}) for {norm_phone}"}


def send_whatsapp_sequence(
    phone: str,
    message_1: str,
    message_2: str,
    *,
    serial: Optional[str] = None,
    dry_run: bool = False,
    ignore_hours: bool = False,
) -> Dict[str, str]:
    """
    Sends a human-like 2-part WhatsApp outreach:
      1) Checks active Karachi business hours (11:30 AM-2:00 PM or 5:00 PM-8:30 PM PKT)
      2) Sends Message 1 (greeting + genuine review compliment)
      3) Waits 5-8 seconds like a real person typing
      4) Sends Message 2 (missing website + soft free demo offer + low-pressure question)
    """
    if not dry_run and not ignore_hours:
        in_window, window_msg = is_within_karachi_business_hours()
        if not in_window:
            return {"status": "outside_hours", "detail": window_msg}

    norm_phone = normalize_pk_phone(phone)
    if not norm_phone:
        return {"status": "error", "detail": f"Invalid PK mobile number: {phone}"}

    if dry_run:
        return {
            "status": "dry_run",
            "detail": (
                f"Would send 2-part WhatsApp to {norm_phone}:\n"
                f"  [Msg 1]: {message_1}\n"
                f"  [Wait 5-8s]\n"
                f"  [Msg 2]: {message_2}"
            ),
        }

    # Send Message 1
    res1 = send_whatsapp_message(norm_phone, message_1, serial=serial, dry_run=False)
    if res1["status"] != "sent":
        return res1

    # Human typing pause (5-8 seconds) before Message 2
    delay_s = random.uniform(5.0, 8.0)
    print(f"Humanizer pause: waiting {delay_s:.1f}s before sending Message 2...")
    time.sleep(delay_s)

    # Send Message 2
    res2 = send_whatsapp_message(norm_phone, message_2, serial=serial, dry_run=False)
    if res2["status"] != "sent":
        return {
            "status": "sent",
            "detail": f"Msg 1 sent; Msg 2 issue ({res2['status']}): {res2['detail']}",
        }
    return {
        "status": "sent",
        "detail": f"Sent 2-part WhatsApp to {norm_phone} ({delay_s:.1f}s gap)",
    }


def check_whatsapp_notifications(serial: Optional[str] = None) -> List[str]:
    """
    Best-effort check for unread WhatsApp message notifications on the phone.
    """
    ok, detected_serial, _ = check_device(serial)
    if not ok or not detected_serial:
        return []
    rc, out, _ = _run_adb(["shell", "dumpsys", "notification", "--noredact"], serial=detected_serial, timeout=15)
    if rc != 0 or not out:
        return []

    hits = []
    for block in out.split("NotificationRecord("):
        if "com.whatsapp" not in block:
            continue
        title_m = re.search(r"android\.title=String \((.*?)\)", block)
        text_m = re.search(r"android\.text=String \((.*?)\)", block)
        title = title_m.group(1) if title_m else ""
        text = text_m.group(1) if text_m else ""
        if title and "WhatsApp" not in title and text:
            hits.append(f"{title}: {text[:80]}")
    # Deduplicate preserving order
    seen = set()
    unique = []
    for h in hits:
        if h not in seen:
            seen.add(h)
            unique.append(h)
    return unique[:10]
