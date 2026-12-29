"""
Google Maps lead scraper using Playwright headless Chromium.
Rotates across major Pakistani cities & all business niches every day.
Finds local businesses with NO website listed, Google reviews, and phone/email.
"""
from __future__ import annotations

import hashlib
import random
import re
import time
import urllib.parse
from datetime import date
from typing import Callable, Dict, List, Optional

from utils import normalize_pk_phone, today_pkt

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

# Default nearby area around Abdul Rehman's location (5A, 11/11, Nazimabad, Karachi)
USER_HOME_QUERIES = [
    {"category": "Restaurant", "city": "Nazimabad, Karachi", "query": "Restaurants near Nazimabad Karachi"},
    {"category": "Cafe", "city": "Nazimabad, Karachi", "query": "Cafes near Nazimabad Karachi"},
    {"category": "Bakery", "city": "Nazimabad, Karachi", "query": "Bakeries near Nazimabad Karachi"},
    {"category": "Restaurant", "city": "North Nazimabad, Karachi", "query": "Restaurants near North Nazimabad Karachi"},
]

# All major Pakistani cities (rotated automatically each day)
PAKISTAN_CITIES = [
    "Karachi",
    "Lahore",
    "Islamabad",
    "Rawalpindi",
    "Faisalabad",
    "Multan",
    "Peshawar",
    "Quetta",
    "Hyderabad",
    "Gujranwala",
    "Sialkot",
]

# Rotating pool covering every major Pakistani business type
NICHE_POOL = [
    # Education
    {"category": "Private School", "search_term": "Private School"},
    {"category": "Academy / Coaching Center", "search_term": "Coaching Center Academy"},
    # Healthcare
    {"category": "Dental Clinic", "search_term": "Dental Clinic"},
    {"category": "Medical Clinic", "search_term": "Medical Clinic"},
    {"category": "Diagnostic Lab", "search_term": "Diagnostic Lab"},
    # Fitness & Sports
    {"category": "Gym / Fitness Center", "search_term": "Gym Fitness Center"},
    {"category": "Sports Club", "search_term": "Sports Club"},
    # Food & Hospitality
    {"category": "Cafe", "search_term": "Cafe"},
    {"category": "Restaurant", "search_term": "Restaurant"},
    {"category": "Bakery", "search_term": "Bakery"},
    {"category": "Catering Service", "search_term": "Catering Service"},
    # Beauty & Fashion
    {"category": "Beauty Salon", "search_term": "Beauty Salon"},
    {"category": "Spa", "search_term": "Spa"},
    {"category": "Barbershop", "search_term": "Barbershop"},
    {"category": "Boutique", "search_term": "Boutique"},
    # Property & Construction
    {"category": "Real Estate Agency", "search_term": "Real Estate Agency"},
    {"category": "Builder / Construction", "search_term": "Construction Company Builder"},
    {"category": "Interior Designer", "search_term": "Interior Designer"},
    # Auto, Electronics & Home
    {"category": "Auto Workshop", "search_term": "Auto Workshop Car Mechanic"},
    {"category": "Car Showroom", "search_term": "Car Showroom"},
    {"category": "Electronics Store", "search_term": "Electronics Store"},
    {"category": "Furniture Store", "search_term": "Furniture Store"},
    # Services & Retail
    {"category": "Travel Agency", "search_term": "Travel Agency"},
    {"category": "Event Planner", "search_term": "Event Planner"},
    {"category": "Law Firm", "search_term": "Law Firm Lawyer"},
    {"category": "Hardware Store", "search_term": "Hardware Store"},
]


def build_daily_targets(limit: int = 6, seed_date: Optional[date] = None) -> List[Dict[str, str]]:
    """
    Deterministically rotates across ALL Pakistani cities and ALL business niches
    based on the current date (PKT) so every day hits a fresh mix of cities & business types.
    """
    today = seed_date or today_pkt()
    seed = int(hashlib.md5(today.isoformat().encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    cities = PAKISTAN_CITIES[:]
    niches = NICHE_POOL[:]
    rng.shuffle(cities)
    rng.shuffle(niches)

    targets: List[Dict[str, str]] = []
    for i in range(max(1, limit)):
        city = cities[i % len(cities)]
        niche = niches[i % len(niches)]
        targets.append(
            {
                "category": niche["category"],
                "city": city,
                "query": f"{niche['search_term']} in {city}, Pakistan",
            }
        )
    return targets


# Backwards-compatible default reference
DEFAULT_CATEGORIES = build_daily_targets(6)


def _extract_email(text: str) -> str:
    if not text:
        return ""
    for m in EMAIL_REGEX.findall(text):
        low = m.lower()
        if not any(bad in low for bad in ("example.com", "sentry", "google.com", "gstatic")):
            return m
    return ""


def _parse_review_count(text: str) -> int:
    if not text:
        return 0
    m = re.search(r"([\d,]+)", text)
    if not m:
        return 0
    return int(m.group(1).replace(",", ""))


def _is_social_or_real_website(url: str) -> bool:
    return bool((url or "").strip())


def _is_any_duplicate(
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    name: str,
    phone: str,
    email_found: str,
    url: str,
) -> bool:
    """Checks duplicate status against BOTH phone and email when both are present."""
    contacts = [c for c in (phone, email_found) if c]
    if not contacts:
        return is_duplicate_fn(name, None, url)
    return any(is_duplicate_fn(name, c, url) for c in contacts)


def _find_lead_on_page(
    page,
    query: str,
    category: str,
    city: str,
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    max_candidates: int = 18,
) -> Optional[Dict]:
    from playwright.sync_api import TimeoutError as PwTimeout

    maps_url = f"https://www.google.com/maps/search/{urllib.parse.quote_plus(query)}?hl=en"

    try:
        page.goto(maps_url, wait_until="domcontentloaded", timeout=30000)
        time.sleep(3.5)

        for btn_text in ("Accept all", "Reject all"):
            btn = page.locator(f"button:has-text('{btn_text}')")
            if btn.count() > 0:
                try:
                    btn.first.click(timeout=2000)
                    time.sleep(1.5)
                    break
                except Exception as exc:
                    print(f"[Scraper Warning] Consent button click skipped ({btn_text}): {exc}")

        feed = page.locator("div[role='feed']")
        if feed.count() > 0:
            for _ in range(3):
                try:
                    feed.first.evaluate("el => el.scrollBy(0, 1200)")
                    time.sleep(1.2)
                except Exception as exc:
                    print(f"[Scraper Warning] Feed scroll stopped early for '{query}': {exc}")
                    break

        links = page.locator("a.hfpxzc, a[href*='/maps/place/']")
        count = links.count()
        place_urls = []
        seen = set()
        for i in range(min(count, max_candidates)):
            href = links.nth(i).get_attribute("href") or ""
            if href and href not in seen:
                seen.add(href)
                place_urls.append(href)

        for url in place_urls:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=25000)
                time.sleep(2.5)

                name_loc = page.locator("h1.DUwDvf, h1")
                if name_loc.count() == 0:
                    continue
                name = (name_loc.first.inner_text() or "").strip()
                if not name:
                    continue

                if is_duplicate_fn(name, None, url):
                    continue

                # Must have NO website listed
                website_loc = page.locator("a[data-item-id='authority']")
                if website_loc.count() > 0:
                    web_href = (website_loc.first.get_attribute("href") or "").strip()
                    if _is_social_or_real_website(web_href):
                        continue

                rating = ""
                review_count_str = ""
                rating_loc = page.locator("div.F7nice span[aria-hidden='true']")
                if rating_loc.count() > 0:
                    rating = (rating_loc.first.inner_text() or "").strip()
                rc_loc = page.locator("div.F7nice span[aria-label*='review']")
                if rc_loc.count() > 0:
                    review_count_str = (rc_loc.first.get_attribute("aria-label") or "").strip()
                review_count_num = _parse_review_count(review_count_str)

                if review_count_num < 1 and not rating:
                    continue

                phone = ""
                phone_loc = page.locator("button[data-item-id^='phone:tel:']")
                if phone_loc.count() > 0:
                    raw_id = phone_loc.first.get_attribute("data-item-id") or ""
                    phone = raw_id.replace("phone:tel:", "").strip()
                    if not phone:
                        phone = (phone_loc.first.get_attribute("aria-label") or "").replace("Phone:", "").strip()

                # Extract full Google Maps address / location
                address = ""
                addr_loc = page.locator("button[data-item-id='address']")
                if addr_loc.count() > 0:
                    address = (addr_loc.first.get_attribute("aria-label") or "").replace("Address:", "").strip()
                    if not address:
                        address = (addr_loc.first.inner_text() or "").strip()

                # Extract opening hours (best effort)
                opening_hours = ""
                oh_loc = page.locator("button[data-item-id='oh'], div[aria-label*='hours'], button[aria-label*='Hours']")
                if oh_loc.count() > 0:
                    opening_hours = (oh_loc.first.get_attribute("aria-label") or "").strip()
                    if not opening_hours:
                        opening_hours = (oh_loc.first.inner_text() or "").replace("\n", " | ").strip()
                opening_hours = opening_hours[:240]

                body_text = ""
                try:
                    body_text = page.locator("div[role='main']").first.inner_text(timeout=5000)
                except Exception as exc:
                    print(f"[Scraper Warning] Could not read main text for '{name}': {exc}")
                email_found = _extract_email(body_text)

                # Filter landlines early: require a valid PK mobile number OR an email address
                normalized_mobile = normalize_pk_phone(phone) if phone else None
                if not normalized_mobile and not email_found:
                    continue

                if _is_any_duplicate(is_duplicate_fn, name, normalized_mobile or phone, email_found, url):
                    continue

                reviews = _scrape_reviews(page)

                return {
                    "name": name,
                    "category": category,
                    "city": city,
                    "address": address,
                    "opening_hours": opening_hours,
                    "query": query,
                    "place_url": url,
                    "rating": rating,
                    "review_count": review_count_str or str(review_count_num),
                    "phone": phone,
                    "email": email_found,
                    "reviews": reviews,
                }
            except PwTimeout:
                print(f"[Scraper Warning] Timeout loading place URL for '{query}'")
                continue
            except Exception as exc:
                print(f"[Scraper Warning] Error scraping place for '{query}': {exc}")
                continue
    except PwTimeout:
        print(f"[Scraper Warning] Timeout loading Maps search for '{query}'")
    except Exception as exc:
        print(f"[Scraper Warning] Search failed for '{query}': {exc}")

    return None


def find_leads_for_targets(
    targets: List[Dict[str, str]],
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    *,
    max_candidates: int = 18,
    headless: bool = True,
) -> List[Optional[Dict]]:
    """
    Reuses ONE Chromium browser instance across all targets in a run.
    Returns a list aligned with `targets` where each item is the found lead dict or None.
    """
    from playwright.sync_api import sync_playwright

    results: List[Optional[Dict]] = []
    if not targets:
        return results

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            locale="en-US",
            viewport={"width": 1366, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()
        page.set_default_timeout(15000)

        try:
            for target in targets:
                lead = _find_lead_on_page(
                    page=page,
                    query=target["query"],
                    category=target["category"],
                    city=target.get("city", "Pakistan"),
                    is_duplicate_fn=is_duplicate_fn,
                    max_candidates=max_candidates,
                )
                results.append(lead)
        finally:
            browser.close()

    return results


def find_lead_for_category(
    query: str,
    category: str,
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    *,
    city: str = "Pakistan",
    max_candidates: int = 18,
    headless: bool = True,
) -> Optional[Dict]:
    """
    Searches Google Maps for `query`, checks candidates, and returns the first
    non-duplicate business with NO website listed, Google reviews, and usable contact info.
    """
    results = find_leads_for_targets(
        [{"query": query, "category": category, "city": city}],
        is_duplicate_fn=is_duplicate_fn,
        max_candidates=max_candidates,
        headless=headless,
    )
    return results[0] if results else None


def _scrape_reviews(page, max_reviews: int = 5) -> List[str]:
    reviews: List[str] = []
    try:
        rev_tab = page.locator("button[role='tab']:has-text('Reviews')")
        if rev_tab.count() > 0:
            rev_tab.first.click(timeout=5000)
            time.sleep(2.2)

        more_btns = page.locator("button.w8nwRe.kyuRq")
        for i in range(min(more_btns.count(), 5)):
            try:
                more_btns.nth(i).click(timeout=1000)
            except Exception:
                pass

        spans = page.locator("span.wiI7pd")
        for i in range(min(spans.count(), max_reviews)):
            txt = (spans.nth(i).inner_text() or "").strip()
            if txt:
                reviews.append(txt[:320])
    except Exception as exc:
        print(f"[Scraper Warning] Review extraction failed: {exc}")
    return reviews
