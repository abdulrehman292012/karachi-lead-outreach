"""
Zero-dependency Local Web Control Dashboard for Karachi / All-Pakistan Lead Outreach.
Run: python dashboard.py  (or double-click open_dashboard.bat)
Opens at: http://127.0.0.1:8787
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Timer
from typing import Any, Dict, List

from dotenv import load_dotenv

import storage
import supabase_sync
from utils import is_within_karachi_business_hours, normalize_pk_phone, now_pkt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

HOST = "127.0.0.1"
PORT = 8787
REPO = os.getenv("GITHUB_REPO", "abdulrehman292012/karachi-lead-outreach").strip()
GH_EXE = os.getenv("GH_EXE", r"C:\Program Files\GitHub CLI\gh.exe").strip()
_LAST_REMOTE_SHA = ""
_LAST_SYNC_TIME = ""
_SYNC_LOCK = threading.Lock()


def _get_remote_db_sha() -> str:
    if not os.path.exists(GH_EXE):
        return ""
    try:
        res = subprocess.run(
            [GH_EXE, "api", f"repos/{REPO}/contents/leads.db", "--jq", ".sha"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode == 0:
            return res.stdout.strip()
    except Exception:
        pass
    return ""


def _background_auto_sync(interval_sec: int = 60) -> None:
    """
    Quietly checks GitHub every 60s for a new leads.db commit SHA and
    downloads it automatically so the dashboard stays live without manual clicks.
    """
    global _LAST_REMOTE_SHA
    while True:
        try:
            remote_sha = _get_remote_db_sha()
            if remote_sha and remote_sha != _LAST_REMOTE_SHA:
                with _SYNC_LOCK:
                    out = _sync_from_github()
                    if out.get("ok"):
                        _LAST_REMOTE_SHA = remote_sha
        except Exception:
            pass
        time.sleep(interval_sec)


def _push_lead_status_to_github(lead_id: int, new_status: str | None = None, replied: int | None = None) -> None:
    """
    Quietly syncs a lead's status/replied update back to GitHub leads.db in a background thread
    so the 60s auto-sync never reverts a lead the user just sent.
    """
    if not os.path.exists(GH_EXE):
        return

    def _worker() -> None:
        global _LAST_REMOTE_SHA
        try:
            with _SYNC_LOCK:
                sha_res = subprocess.run(
                    [GH_EXE, "api", f"repos/{REPO}/contents/leads.db", "--jq", ".sha"],
                    capture_output=True, text=True, timeout=20,
                )
                if sha_res.returncode != 0 or not sha_res.stdout.strip():
                    return
                sha = sha_res.stdout.strip()
                with open(storage.DB_PATH, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                import tempfile
                payload = {
                    "message": f"chore: dashboard update lead #{lead_id} [skip ci]",
                    "content": b64,
                    "sha": sha,
                    "branch": "main",
                }
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
                    json.dump(payload, tf)
                    tmp_path = tf.name
                try:
                    put_res = subprocess.run(
                        [GH_EXE, "api", "-X", "PUT", f"repos/{REPO}/contents/leads.db", "--input", tmp_path, "--jq", ".content.sha"],
                        capture_output=True, text=True, timeout=30,
                    )
                    if put_res.returncode == 0 and put_res.stdout.strip():
                        _LAST_REMOTE_SHA = put_res.stdout.strip()
                finally:
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        pass
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def _load_all_data() -> Dict[str, Any]:
    storage.init_db()
    with storage.get_conn() as conn:
        leads = [dict(r) for r in conn.execute("SELECT * FROM leads ORDER BY id DESC").fetchall()]
        runs = [dict(r) for r in conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 15").fetchall()]
    in_hrs, hrs_msg = is_within_karachi_business_hours()
    counts = {
        "total": len(leads),
        "sent": sum(1 for l in leads if l.get("status") == "sent"),
        "cloud_queued": sum(1 for l in leads if l.get("status") == "cloud_queued"),
        "replied": sum(1 for l in leads if int(l.get("replied") or 0) == 1),
        "skipped": sum(1 for l in leads if l.get("status") == "skipped"),
        "followups": len(storage.get_pending_follow_ups()),
    }
    return {
        "pkt_now": now_pkt().strftime("%Y-%m-%d %I:%M %p PKT"),
        "in_business_hours": in_hrs,
        "hours_msg": hrs_msg,
        "supabase_connected": supabase_sync.is_configured(),
        "auto_sync": True,
        "last_sync": _LAST_SYNC_TIME,
        "repo": REPO,
        "counts": counts,
        "leads": leads,
        "runs": runs,
    }


def _sync_from_github() -> Dict[str, Any]:
    if not os.path.exists(GH_EXE):
        return {"ok": False, "error": "gh CLI not found"}
    try:
        res = subprocess.run(
            [GH_EXE, "api", f"repos/{REPO}/contents/leads.db", "--jq", ".content"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return {"ok": False, "error": res.stderr.strip() or "Failed to fetch leads.db"}
        raw = base64.b64decode("".join(res.stdout.split()))
        tmp = storage.DB_PATH + ".tmp"
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, storage.DB_PATH)
        storage.init_db()
        global _LAST_SYNC_TIME
        _LAST_SYNC_TIME = now_pkt().strftime("%I:%M:%S %p PKT")
        return {"ok": True, "message": "Synced latest leads.db from GitHub!"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _trigger_cloud_run(dry_run: bool = False) -> Dict[str, Any]:
    if not os.path.exists(GH_EXE):
        return {"ok": False, "error": "gh CLI not found"}
    try:
        cmd = [
            GH_EXE,
            "workflow",
            "run",
            "daily_outreach.yml",
            "-R",
            REPO,
            "-f",
            f"dry_run={'true' if dry_run else 'false'}",
            "-f",
            "force_hours=false",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if res.returncode == 0:
            return {"ok": True, "message": "GitHub Actions Cloud Run triggered! Email will arrive in ~3 min."}
        return {"ok": False, "error": res.stderr.strip() or res.stdout.strip()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Abdul Rehman — Lead Outreach Control Center</title>
<style>
  :root {
    --bg: #0b1120; --panel: #111827; --card: #162033; --border: #24324a;
    --text: #e5eefb; --muted: #94a3b8; --green: #22c55e; --blue: #3b82f6;
    --amber: #f59e0b; --purple: #a855f7; --red: #ef4444;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--text); }
  .wrap { max-width: 1180px; margin: 0 auto; padding: 20px; }
  header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px; }
  h1 { margin: 0; font-size: 22px; }
  .sub { color: var(--muted); font-size: 13px; margin-top: 3px; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; }
  button, .btn {
    border: 1px solid var(--border); background: var(--card); color: var(--text);
    padding: 8px 13px; border-radius: 8px; font-size: 13px; font-weight: 600;
    cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
  }
  button:hover, .btn:hover { filter: brightness(1.12); }
  .btn-green { background: #16a34a; border-color: #16a34a; color: #fff; }
  .btn-blue { background: #2563eb; border-color: #2563eb; color: #fff; }
  .btn-amber { background: #d97706; border-color: #d97706; color: #fff; }
  .btn-purple { background: #7e22ce; border-color: #7e22ce; color: #fff; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 12px; margin-bottom: 18px; }
  .stat { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 14px; }
  .stat .k { font-size: 12px; color: var(--muted); }
  .stat .v { font-size: 26px; font-weight: 700; margin-top: 4px; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; align-items: center; }
  input, select {
    background: var(--panel); color: var(--text); border: 1px solid var(--border);
    padding: 9px 12px; border-radius: 8px; font-size: 13px;
  }
  input { flex: 1; min-width: 220px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 14px; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 15px; display: flex; flex-direction: column; gap: 10px; }
  .row { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
  .name { font-size: 15px; font-weight: 700; }
  .badge { font-size: 11px; padding: 3px 8px; border-radius: 999px; font-weight: 600; white-space: nowrap; }
  .b-sent { background: rgba(34,197,94,.18); color: #4ade80; }
  .b-cloud_queued { background: rgba(245,158,11,.18); color: #fbbf24; }
  .b-skipped { background: rgba(148,163,184,.18); color: #cbd5e1; }
  .b-replied { background: rgba(168,85,247,.25); color: #d8b4fe; }
  .meta { background: var(--card); border-radius: 8px; padding: 9px 10px; font-size: 12px; color: #cbd5e1; line-height: 1.55; }
  .box { background: #0f172a; border: 1px solid var(--border); border-radius: 8px; padding: 9px 10px; font-size: 12px; line-height: 1.5; white-space: pre-wrap; color: #dbeafe; }
  .card-btns { display: flex; flex-wrap: wrap; gap: 6px; }
  .card-btns .btn, .card-btns button { font-size: 12px; padding: 6px 10px; }
  #toast { position: fixed; bottom: 18px; right: 18px; background: #1e293b; border: 1px solid #38bdf8; color: #fff; padding: 11px 16px; border-radius: 10px; font-size: 13px; display: none; z-index: 99; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>🚀 All-Pakistan Lead Outreach Control Center</h1>
      <div class="sub" id="statusLine">Loading live data...</div>
    </div>
    <div class="actions">
      <button class="btn-blue" onclick="syncGithub()">🔄 Sync from GitHub</button>
      <button class="btn-green" onclick="runCloud(false)">▶ Run Cloud Bot Now</button>
      <button class="btn-purple" onclick="syncSupabase()">🗄️ Sync Supabase</button>
      <a class="btn" href="/api/export.csv">📥 Export CSV</a>
    </div>
  </header>

  <section class="stats" id="stats"></section>

  <div class="toolbar">
    <input id="q" placeholder="Search business name, city, phone, address..." oninput="render()" />
    <select id="statusFilter" onchange="render()">
      <option value="all">All Statuses</option>
      <option value="cloud_queued">Ready Queue (cloud_queued)</option>
      <option value="sent">Sent</option>
      <option value="replied">Replied</option>
      <option value="skipped">Skipped</option>
    </select>
  </div>

  <section class="grid" id="grid"></section>
</div>
<div id="toast"></div>

<script>
let DATA = null;

function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.display = 'block';
  setTimeout(() => t.style.display = 'none', 3500);
}

async function loadData() {
  const res = await fetch('/api/data');
  DATA = await res.json();
  document.getElementById('statusLine').textContent =
    `${DATA.pkt_now} | ${DATA.in_business_hours ? '🟢 Active PKT Window' : '🟡 Outside PKT Window'} | ` +
    `Auto-Sync: 🟢 ON${DATA.last_sync ? ' (Last: ' + DATA.last_sync + ')' : ''} | ` +
    `Supabase: ${DATA.supabase_connected ? '🟢 Connected' : '⚪ Not Connected (SQLite active)'}`;
  const c = DATA.counts;
  document.getElementById('stats').innerHTML = `
    <div class="stat"><div class="k">Total Unique Leads</div><div class="v">${c.total}</div></div>
    <div class="stat"><div class="k">Ready Queue</div><div class="v" style="color:#fbbf24">${c.cloud_queued}</div></div>
    <div class="stat"><div class="k">Sent</div><div class="v" style="color:#4ade80">${c.sent}</div></div>
    <div class="stat"><div class="k">Replied</div><div class="v" style="color:#d8b4fe">${c.replied}</div></div>
    <div class="stat"><div class="k">Pending Follow-Ups</div><div class="v" style="color:#60a5fa">${c.followups}</div></div>
    <div class="stat"><div class="k">Skipped</div><div class="v" style="color:#94a3b8">${c.skipped}</div></div>
  `;
  render();
}

function esc(s) {
  return String(s || '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

function waLink(phone, msg) {
  const digits = String(phone || '').replace(/\D/g, '');
  if (!digits) return '';
  return `https://wa.me/${digits}?text=${encodeURIComponent(msg)}`;
}

function copyText(text, label) {
  navigator.clipboard.writeText(text || '').then(() => toast(`${label} copied!`));
}

async function updateLead(id, patch, silent) {
  // Optimistic instant UI update so user sees change immediately
  if (DATA && DATA.leads) {
    const item = DATA.leads.find(x => x.id === id);
    if (item) {
      Object.assign(item, patch);
      render();
    }
  }
  const res = await fetch('/api/lead/update', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({id, ...patch})
  });
  const out = await res.json();
  if (!silent) toast(out.ok ? 'Saved & synced to GitHub!' : (out.error || 'Error'));
  loadData();
}

function autoMarkSent(id) {
  // Clicking 1-Tap WhatsApp opens WhatsApp in new tab AND marks lead as sent immediately
  updateLead(id, {status: 'sent'}, true);
  toast('Opened WhatsApp — marked as SENT automatically!');
}

async function syncGithub() {
  toast('Syncing from GitHub...');
  const res = await fetch('/api/sync-github', {method:'POST'});
  const out = await res.json();
  toast(out.ok ? out.message : out.error);
  loadData();
}

async function runCloud(dryRun) {
  toast('Triggering GitHub Actions...');
  const res = await fetch('/api/run-cloud', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({dry_run: dryRun})
  });
  const out = await res.json();
  toast(out.ok ? out.message : out.error);
}

async function syncSupabase() {
  toast('Syncing to Supabase...');
  const res = await fetch('/api/sync-supabase', {method:'POST'});
  const out = await res.json();
  toast(out.ok ? `Synced ${out.synced} leads to Supabase!` : (out.error || out.last_error));
}

function mailtoLink(email, subject, msg) {
  return `mailto:${encodeURIComponent(email)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(msg)}`;
}

function render() {
  if (!DATA) return;
  const q = document.getElementById('q').value.trim().toLowerCase();
  const st = document.getElementById('statusFilter').value;
  const items = DATA.leads.filter(l => {
    if (st === 'replied' && !l.replied) return false;
    else if (st !== 'all' && st !== 'replied' && l.status !== st) return false;
    if (q) {
      const hay = `${l.name} ${l.category} ${l.city} ${l.contact} ${l.address}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById('grid').innerHTML = items.map(l => {
    const fullMsg = [l.msg_part1, l.msg_part2].filter(Boolean).join('\n\n') || l.generated_message || '';
    const isEmail = l.contact && l.contact.includes('@');
    const isPhone = l.contact && !isEmail && !l.contact.startsWith('http') && l.contact.replace(/\D/g, '').length >= 10;
    const link = isPhone ? waLink(l.contact, fullMsg) : '';
    const mLink = isEmail ? mailtoLink(l.contact, `Quick website idea for ${l.name}`, fullMsg) : '';
    const igLink = l.instagram || '';
    const mapUrl = l.place_url || '';
    const badgeClass = l.replied ? 'b-replied' : `b-${l.status}`;
    const badgeText = l.replied ? 'replied' : l.status;
    return `
      <div class="card">
        <div class="row">
          <div>
            <div class="name">${esc(l.name)}</div>
            <div class="sub">${l.region === 'international' ? '🌍 ' : '🇵🇰 '}${esc(l.category)} ${l.city ? '· ' + esc(l.city) : ''} · ${esc(l.contact)}</div>
          </div>
          <span class="badge ${badgeClass}">${esc(badgeText)}</span>
        </div>
        <div class="meta">
          ${l.trust_score ? `<strong>Trust Score:</strong> ${esc(l.trust_score)}/100<br>` : ''}
          ${l.rating ? `<strong>Rating:</strong> ${esc(l.rating)} (${esc(l.review_count)})<br>` : ''}
          ${l.address ? `<strong>Address:</strong> ${esc(l.address)}<br>` : ''}
          ${l.opening_hours ? `<strong>Hours:</strong> ${esc(l.opening_hours)}<br>` : ''}
          <strong>Saved:</strong> ${esc((l.timestamp || '').slice(0,16).replace('T',' '))}
        </div>
        ${l.demo_concept ? `<div class="box"><strong>💡 Website Blueprint:</strong>\n${esc(l.demo_concept)}</div>` : ''}
        <div class="card-btns">
          ${mLink ? `<a class="btn btn-amber" onclick="autoMarkSent(${l.id})" href="${esc(mLink)}">📧 1-Tap Email</a>` : ''}
          ${link ? `<a class="btn btn-green" target="_blank" onclick="autoMarkSent(${l.id})" href="${esc(link)}">💬 1-Tap WhatsApp</a>` : ''}
          ${igLink ? `<a class="btn btn-purple" target="_blank" href="${esc(igLink)}">📸 Direct IG</a>` : ''}
          ${mapUrl ? `<a class="btn btn-blue" target="_blank" href="${esc(mapUrl)}">${l.channel === 'web_job' ? '🔗 Post' : '📍 Maps'}</a>` : ''}
          <button onclick='copyText(${JSON.stringify(fullMsg)}, "Message")'>📋 Copy Msg</button>
          ${l.demo_concept ? `<button onclick='copyText(${JSON.stringify(l.demo_concept)}, "Blueprint")'>🧱 Copy Blueprint</button>` : ''}
          ${l.status !== 'sent' ? `<button class="btn-amber" onclick="updateLead(${l.id},{status:'sent'})">✅ Mark Sent</button>` : ''}
          ${!l.replied ? `<button class="btn-purple" onclick="updateLead(${l.id},{replied:1})">🙋 Replied</button>` : ''}
        </div>
      </div>`;
  }).join('') || '<div class="sub">No leads match your filter.</div>';
}

loadData();
setInterval(loadData, 30000);
</script>
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            raw = DASHBOARD_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/api/data":
            self._send_json(_load_all_data())
        elif parsed.path == "/api/export.csv":
            data = _load_all_data()
            buf = io.StringIO()
            fields = ["id", "name", "category", "city", "contact", "address", "opening_hours", "rating", "review_count", "place_url", "status", "replied", "demo_concept", "timestamp"]
            w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            for r in data["leads"]:
                w.writerow(r)
            raw = buf.getvalue().encode("utf-8-sig")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="pakistan_leads.csv"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length).decode("utf-8", errors="replace") if length else "{}"
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            payload = {}

        if self.path == "/api/sync-github":
            self._send_json(_sync_from_github())
        elif self.path == "/api/run-cloud":
            self._send_json(_trigger_cloud_run(bool(payload.get("dry_run"))))
        elif self.path == "/api/sync-supabase":
            self._send_json(supabase_sync.sync_all_from_sqlite(storage.DB_PATH))
        elif self.path == "/api/lead/update":
            lead_id = int(payload.get("id") or 0)
            if not lead_id:
                self._send_json({"ok": False, "error": "Missing id"}, 400)
                return
            with storage.get_conn() as conn:
                if "status" in payload:
                    conn.execute("UPDATE leads SET status = ? WHERE id = ?", (str(payload["status"]), lead_id))
                if "replied" in payload:
                    conn.execute("UPDATE leads SET replied = ? WHERE id = ?", (int(payload["replied"]), lead_id))
                conn.commit()
            _push_lead_status_to_github(lead_id, payload.get("status"), payload.get("replied"))
            self._send_json({"ok": True})
        else:
            self._send_json({"ok": False, "error": "Not found"}, 404)


def main() -> None:
    storage.init_db()
    url = f"http://{HOST}:{PORT}"
    print(f"Lead Outreach Control Center running at {url}")
    print("Auto-sync enabled: checks GitHub every 60s, refreshes UI every 30s.")
    print("Press Ctrl+C to stop.")
    t = threading.Thread(target=_background_auto_sync, kwargs={"interval_sec": 60}, daemon=True)
    t.start()
    Timer(0.8, lambda: webbrowser.open(url)).start()
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
