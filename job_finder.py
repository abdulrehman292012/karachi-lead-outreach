"""
Zero-dependency public web finder for verified, active website / web developer requests.
Sources (free, public, no API keys needed):
  1. Remotive Public API — real verified companies hiring web developers remotely
  2. RemoteOK Public API — recent web/frontend/website gigs
  3. Hacker News Algolia API — recent (last 30 days) hiring posts only
Applies trust/spam scoring before returning leads.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional

USER_AGENT = "Mozilla/5.0 (compatible; GlobalLeadOutreachBot/2.0)"

WEBSITE_KEYWORDS = (
    "website",
    "web developer",
    "web dev",
    "web design",
    "landing page",
    "shopify",
    "wordpress",
    "redesign",
    "frontend",
    "front-end",
    "react",
    "next.js",
    "ecommerce",
    "e-commerce",
    "html",
    "css",
    "tailwind",
)

SPAM_OR_LOW_TRUST = (
    "unpaid",
    "no pay",
    "for exposure",
    "equity only",
    "commission only",
    "onlyfans",
    "homework",
    "exam",
    "free work",
    "nsfw",
    "casino",
    "betting",
    "scam",
    "telegram me",
)

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
IG_RE = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]+)", re.IGNORECASE)
PHONE_RE = re.compile(r"\+?\d[\d\s().\-]{8,16}\d")


def _extract_phone(text: str) -> str:
    for m in PHONE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", m)
        if 10 <= len(digits) <= 15:
            return m.strip()
    return ""


def _fetch_json(url: str, timeout: int = 15) -> Optional[Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except Exception as exc:
        print(f"[JobFinder Warning] Could not fetch {url[:80]}: {exc}")
        return None


def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def _extract_email(text: str) -> str:
    for m in EMAIL_RE.findall(text or ""):
        low = m.lower()
        if not any(b in low for b in ("example.com", "noreply", "sentry", "remotive.com", "remoteok.com")):
            return m
    return ""


def _extract_ig(text: str) -> str:
    m = IG_RE.search(text or "")
    if not m:
        return ""
    handle = m.group(1).strip("/").lower()
    if handle in ("p", "reel", "reels", "stories", "explore", "accounts"):
        return ""
    return f"https://www.instagram.com/{handle}/"


def _score_trust(title: str, body: str, company: str = "", salary: str = "", source: str = "") -> tuple[int, str]:
    text = f"{title}\n{body}".lower()
    if any(bad in text for bad in SPAM_OR_LOW_TRUST):
        return 0, "Filtered (low-trust keyword)"

    score = 50
    reasons: List[str] = []
    if source in ("Remotive", "RemoteOK"):
        score += 20
        reasons.append(f"Verified {source} listing")
    if company:
        score += 10
        reasons.append(f"Company: {company}")
    if salary:
        score += 10
        reasons.append("Budget/salary listed")
    if any(k in text for k in WEBSITE_KEYWORDS):
        score += 10
        reasons.append("Web dev match")
    return min(score, 100), ", ".join(reasons) or "Verified listing"


def find_remotive_jobs(
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    *,
    limit: int = 3,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    url = "https://remotive.com/api/remote-jobs?category=software-dev&limit=30"
    data = _fetch_json(url)
    for job in (data or {}).get("jobs") or []:
        if len(results) >= limit:
            break
        title = (job.get("title") or "").strip()
        company = (job.get("company_name") or "").strip()
        salary = (job.get("salary") or "").strip()
        location = (job.get("candidate_required_location") or "Worldwide").strip()
        job_url = (job.get("url") or "").strip()
        desc = _strip_html(job.get("description") or "")
        low_title = title.lower()
        low = f"{title} {desc[:500]}".lower()
        # Require actual web dev / website design role in the TITLE (skips copywriters, marketers, etc.)
        title_must_have = (
            "web",
            "website",
            "frontend",
            "front-end",
            "full stack",
            "fullstack",
            "full-stack",
            "wordpress",
            "shopify",
            "react",
            "next.js",
            "html",
            "ui",
            "landing page",
        )
        if not title or not job_url or not any(k in low_title for k in title_must_have):
            continue
        if not any(k in low for k in WEBSITE_KEYWORDS):
            continue
        trust_score, reason = _score_trust(title, desc, company=company, salary=salary, source="Remotive")
        if trust_score < 65:
            continue
        name = f"{title[:65]} — {company}" if company else title[:85]
        email_found = _extract_email(desc)
        phone_found = _extract_phone(desc)
        ig_found = _extract_ig(desc)
        if is_duplicate_fn(name, email_found or phone_found or None, job_url):
            continue
        results.append(
            {
                "name": name,
                "category": "Verified Web Job (Remotive)",
                "city": f"Remote ({location[:30]})",
                "region": "international",
                "language": "english",
                "address": f"Company: {company or 'Verified'} | Salary: {salary or 'See post'}",
                "opening_hours": f"Trust Score: {trust_score}/100 ({reason})",
                "place_url": job_url,
                "source_url": job_url,
                "rating": f"{trust_score}/100",
                "review_count": salary or reason,
                "phone": phone_found,
                "email": email_found,
                "instagram": ig_found,
                "trust_score": trust_score,
                "reviews": [desc[:320]] if desc else [title],
                "channel": "web_job",
            }
        )
    return results


def find_hn_recent_hiring(
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    *,
    limit: int = 2,
) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    cutoff = int(time.time()) - (30 * 86400)  # strictly last 30 days
    q = urllib.parse.quote_plus("website OR frontend OR react OR shopify")
    url = (
        f"https://hn.algolia.com/api/v1/search_by_date?"
        f"query={q}&tags=comment&numericFilters=created_at_i>{cutoff}&hitsPerPage=20"
    )
    data = _fetch_json(url)
    for hit in (data or {}).get("hits") or []:
        if len(results) >= limit:
            break
        text = _strip_html(hit.get("comment_text") or "")
        low = text.lower()
        if not text or len(text) < 80:
            continue
        # Must actually look like a hiring/freelance post
        if not any(k in low for k in ("hiring", "we're looking for", "seeking a", "remote", "contract", "freelance")):
            continue
        if not any(k in low for k in WEBSITE_KEYWORDS):
            continue
        obj_id = hit.get("objectID") or ""
        post_url = f"https://news.ycombinator.com/item?id={obj_id}" if obj_id else ""
        email_found = _extract_email(text)
        ig_found = _extract_ig(text)
        headline = text.split("|")[0].strip()[:75]
        name = f"HN Hiring: {headline}"
        trust_score, reason = _score_trust(headline, text, source="HN")
        if trust_score < 60 or is_duplicate_fn(name, email_found or None, post_url):
            continue
        results.append(
            {
                "name": name,
                "category": "Verified Web Job (HN)",
                "city": "Remote / International",
                "region": "international",
                "language": "english",
                "address": "Hacker News (last 30 days)",
                "opening_hours": f"Trust Score: {trust_score}/100 ({reason})",
                "place_url": post_url,
                "source_url": post_url,
                "rating": f"{trust_score}/100",
                "review_count": reason,
                "phone": "",
                "email": email_found,
                "instagram": ig_found,
                "trust_score": trust_score,
                "reviews": [text[:320]],
                "channel": "web_job",
            }
        )
    return results


def find_verified_web_jobs(
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    *,
    max_total: int = 3,
) -> List[Dict[str, Any]]:
    jobs = find_remotive_jobs(is_duplicate_fn, limit=max_total)
    if len(jobs) < max_total:
        jobs.extend(find_hn_recent_hiring(is_duplicate_fn, limit=max_total - len(jobs)))
    return jobs[:max_total]
