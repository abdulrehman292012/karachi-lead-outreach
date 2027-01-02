"""
Google Maps lead scraper using Playwright headless Chromium.
Supports BOTH:
  - Pakistan local businesses (11 cities, Hinglish outreach)
  - International small shop owners (UK/London, Canada, USA, Australia, UAE — English outreach)
Rotates across 50 business niches every day and extracts address, hours, phone, email, & public Instagram.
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
INSTAGRAM_REGEX = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]+)", re.IGNORECASE)
INTL_PHONE_REGEX = re.compile(r"\+?\d[\d\s().\-]{7,18}\d")

# Default nearby area around Abdul Rehman's location (5A, 11/11, Nazimabad, Karachi)
USER_HOME_QUERIES = [
    {"category": "Restaurant", "city": "Nazimabad, Karachi", "region": "pakistan", "language": "hinglish", "query": "Restaurants near Nazimabad Karachi"},
    {"category": "Cafe", "city": "Nazimabad, Karachi", "region": "pakistan", "language": "hinglish", "query": "Cafes near Nazimabad Karachi"},
    {"category": "Bakery", "city": "Nazimabad, Karachi", "region": "pakistan", "language": "hinglish", "query": "Bakeries near Nazimabad Karachi"},
    {"category": "Restaurant", "city": "North Nazimabad, Karachi", "region": "pakistan", "language": "hinglish", "query": "Restaurants near North Nazimabad Karachi"},
]

# Major Pakistani cities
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

# International cities (UK / London, Canada, USA, Australia, UAE)
INTERNATIONAL_LOCATIONS = [
    {"city": "London, UK", "country": "United Kingdom"},
    {"city": "Manchester, UK", "country": "United Kingdom"},
    {"city": "Birmingham, UK", "country": "United Kingdom"},
    {"city": "Leeds, UK", "country": "United Kingdom"},
    {"city": "Glasgow, UK", "country": "United Kingdom"},
    {"city": "Toronto, Canada", "country": "Canada"},
    {"city": "Vancouver, Canada", "country": "Canada"},
    {"city": "Calgary, Canada", "country": "Canada"},
    {"city": "Montreal, Canada", "country": "Canada"},
    {"city": "Austin, USA", "country": "USA"},
    {"city": "Dallas, USA", "country": "USA"},
    {"city": "Chicago, USA", "country": "USA"},
    {"city": "Miami, USA", "country": "USA"},
    {"city": "Houston, USA", "country": "USA"},
    {"city": "Atlanta, USA", "country": "USA"},
    {"city": "Sydney, Australia", "country": "Australia"},
    {"city": "Melbourne, Australia", "country": "Australia"},
    {"city": "Dubai, UAE", "country": "United Arab Emirates"},
]

# 50 distinct business categories / niches (rotated automatically each day)
NICHE_POOL = [
    # Education (1-4)
    {"category": "Private School", "search_term": "Private School"},
    {"category": "Academy / Coaching Center", "search_term": "Tutoring Center Academy"},
    {"category": "Preschool / Daycare", "search_term": "Preschool Daycare"},
    {"category": "Music / Art School", "search_term": "Music School Art Studio"},
    # Healthcare (5-10)
    {"category": "Dental Clinic", "search_term": "Dental Clinic"},
    {"category": "Medical Clinic", "search_term": "Medical Clinic"},
    {"category": "Physiotherapy Clinic", "search_term": "Physiotherapy Clinic"},
    {"category": "Optician / Eye Clinic", "search_term": "Optician Eye Clinic"},
    {"category": "Veterinary Clinic", "search_term": "Veterinary Clinic"},
    {"category": "Diagnostic Lab", "search_term": "Diagnostic Lab"},
    # Fitness & Sports (11-14)
    {"category": "Gym / Fitness Center", "search_term": "Gym Fitness Center"},
    {"category": "Yoga / Pilates Studio", "search_term": "Yoga Pilates Studio"},
    {"category": "Martial Arts Academy", "search_term": "Martial Arts Gym"},
    {"category": "Sports Club", "search_term": "Sports Club"},
    # Food & Hospitality (15-21)
    {"category": "Cafe", "search_term": "Independent Cafe"},
    {"category": "Restaurant", "search_term": "Local Restaurant"},
    {"category": "Bakery", "search_term": "Bakery"},
    {"category": "Dessert Shop", "search_term": "Dessert Shop Ice Cream"},
    {"category": "Catering Service", "search_term": "Catering Service"},
    {"category": "Butcher / Meat Shop", "search_term": "Halal Butcher Meat Shop"},
    {"category": "Grocery / Mini Mart", "search_term": "Local Grocery Store"},
    # Beauty & Fashion (22-28)
    {"category": "Beauty Salon", "search_term": "Beauty Salon"},
    {"category": "Spa", "search_term": "Day Spa"},
    {"category": "Barbershop", "search_term": "Barbershop"},
    {"category": "Nail Salon", "search_term": "Nail Salon"},
    {"category": "Boutique", "search_term": "Clothing Boutique"},
    {"category": "Tailor / Alterations", "search_term": "Tailor Alterations Shop"},
    {"category": "Jewelry Shop", "search_term": "Jewelry Store"},
    # Home & Property Services (29-36)
    {"category": "Real Estate Agency", "search_term": "Real Estate Agency"},
    {"category": "Builder / Construction", "search_term": "Construction Company Builder"},
    {"category": "Interior Designer", "search_term": "Interior Designer"},
    {"category": "Plumber", "search_term": "Plumber Service"},
    {"category": "Electrician", "search_term": "Electrician Service"},
    {"category": "Roofing Contractor", "search_term": "Roofing Contractor"},
    {"category": "Landscaping / Gardening", "search_term": "Landscaping Service"},
    {"category": "Cleaning Service", "search_term": "Home Cleaning Service"},
    # Auto, Tech & Retail (37-44)
    {"category": "Auto Workshop", "search_term": "Auto Repair Workshop"},
    {"category": "Car Wash / Detailing", "search_term": "Car Wash Detailing"},
    {"category": "Car Showroom", "search_term": "Used Car Dealership"},
    {"category": "Phone Repair Shop", "search_term": "Mobile Phone Repair Shop"},
    {"category": "Electronics Store", "search_term": "Electronics Store"},
    {"category": "Furniture Store", "search_term": "Furniture Store"},
    {"category": "Florist / Flower Shop", "search_term": "Florist Flower Shop"},
    {"category": "Hardware Store", "search_term": "Hardware Store"},
    # Professional & Events (45-50)
    {"category": "Travel Agency", "search_term": "Travel Agency"},
    {"category": "Event Planner", "search_term": "Event Planner"},
    {"category": "Wedding Photographer", "search_term": "Wedding Photographer"},
    {"category": "Law Firm", "search_term": "Law Firm Solicitor"},
    {"category": "Accounting Firm", "search_term": "Accountant Tax Service"},
    {"category": "Printing / Signage Shop", "search_term": "Print Shop Signage"},
]


def build_daily_targets(
    limit: int = 6,
    seed_date: Optional[date] = None,
    region: str = "mixed",
) -> List[Dict[str, str]]:
    """
    Deterministically rotates across 50 business niches and Pakistan / International cities.
    region: 'mixed' (half PK, half INTL), 'pakistan', or 'international'.
    """
    today = seed_date or today_pkt()
    seed = int(hashlib.md5(f"{today.isoformat()}-{region}".encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    pk_cities = PAKISTAN_CITIES[:]
    intl_locs = INTERNATIONAL_LOCATIONS[:]
    niches = NICHE_POOL[:]
    rng.shuffle(pk_cities)
    rng.shuffle(intl_locs)
    rng.shuffle(niches)

    targets: List[Dict[str, str]] = []
    for i in range(max(1, limit)):
        niche = niches[i % len(niches)]
        if region == "pakistan":
            is_intl = False
        elif region == "international":
            is_intl = True
        else:
            is_intl = (i % 2 == 1)  # alternating PK & INTL

        if is_intl:
            loc = intl_locs[i % len(intl_locs)]
            city_label = loc["city"]
            query = f"{niche['search_term']} in {city_label}"
            targets.append(
                {
                    "category": niche["category"],
                    "city": city_label,
                    "region": "international",
                    "language": "english",
                    "query": query,
                }
            )
        else:
            city_label = pk_cities[i % len(pk_cities)]
            query = f"{niche['search_term']} in {city_label}, Pakistan"
            targets.append(
                {
                    "category": niche["category"],
                    "city": city_label,
                    "region": "pakistan",
                    "language": "hinglish",
                    "query": query,
                }
            )
    return targets


DEFAULT_CATEGORIES = build_daily_targets(6, region="mixed")


def _extract_email(text: str) -> str:
    if not text:
        return ""
    for m in EMAIL_REGEX.findall(text):
        low = m.lower()
        if not any(bad in low for bad in ("example.com", "sentry", "google.com", "gstatic")):
            return m
    return ""


def _extract_instagram(text: str, hrefs: Optional[List[str]] = None) -> str:
    pool = list(hrefs or []) + [text or ""]
    for chunk in pool:
        m = INSTAGRAM_REGEX.search(chunk or "")
        if m:
            handle = m.group(1).strip("/").lower()
            if handle and handle not in ("p", "reel", "reels", "stories", "explore", "accounts", "about"):
                return f"https://www.instagram.com/{handle}/"
    return ""


def _parse_review_count(text: str) -> int:
    if not text:
        return 0
    m = re.search(r"([\d,]+)", text)
    if not m:
        return 0
    return int(m.group(1).replace(",", ""))


def _is_social_or_real_website(url: str) -> bool:
    """
    Returns True only if it's a real standalone website.
    If the business ONLY links an Instagram page as its website, treat as NO standalone website!
    """
    u = (url or "").strip().lower()
    if not u:
        return False
    if "instagram.com/" in u:
        return False
    return True


def _is_any_duplicate(
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    name: str,
    phone: str,
    email_found: str,
    url: str,
) -> bool:
    contacts = [c for c in (phone, email_found) if c]
    if not contacts:
        return is_duplicate_fn(name, None, url)
    return any(is_duplicate_fn(name, c, url) for c in contacts)


def _normalize_intl_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    return digits if 9 <= len(digits) <= 15 else ""


def _scrape_single_target(
    page,
    *,
    query: str,
    category: str,
    city: str,
    region: str,
    language: str,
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
                except Exception:
                    pass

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

                # Check standalone website link (allow businesses with ONLY Instagram or NO website)
                web_href = ""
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

                address = ""
                addr_loc = page.locator("button[data-item-id='address']")
                if addr_loc.count() > 0:
                    address = (addr_loc.first.get_attribute("aria-label") or "").replace("Address:", "").strip()
                    if not address:
                        address = (addr_loc.first.inner_text() or "").strip()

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
                instagram = _extract_instagram(body_text, [web_href])

                # Region-aware contact check
                if region == "pakistan":
                    normalized_mobile = normalize_pk_phone(phone) if phone else None
                    if not normalized_mobile and not email_found and not instagram:
                        continue
                    dedup_phone = normalized_mobile or phone
                else:
                    intl_digits = _normalize_intl_phone(phone)
                    if not intl_digits and not email_found and not instagram:
                        continue
                    dedup_phone = intl_digits or phone

                if _is_any_duplicate(is_duplicate_fn, name, dedup_phone, email_found, url):
                    continue

                reviews = _scrape_reviews(page)

                return {
                    "name": name,
                    "category": category,
                    "city": city,
                    "region": region,
                    "language": language,
                    "address": address,
                    "opening_hours": opening_hours,
                    "query": query,
                    "place_url": url,
                    "source_url": url,
                    "rating": rating,
                    "review_count": review_count_str or str(review_count_num),
                    "phone": dedup_phone if region == "pakistan" and normalize_pk_phone(phone) else phone,
                    "email": email_found,
                    "instagram": instagram,
                    "reviews": reviews,
                }
            except PwTimeout:
                continue
            except Exception as exc:
                print(f"[Scraper Warning] Candidate failed for '{query}': {exc}")
                continue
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
            for item in targets:
                lead = _scrape_single_target(
                    page,
                    query=item["query"],
                    category=item["category"],
                    city=item.get("city", "Pakistan"),
                    region=item.get("region", "pakistan"),
                    language=item.get("language", "hinglish"),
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
    region: str = "pakistan",
    language: str = "hinglish",
    max_candidates: int = 18,
    headless: bool = True,
) -> Optional[Dict]:
    found = find_leads_for_targets(
        [{"query": query, "category": category, "city": city, "region": region, "language": language}],
        is_duplicate_fn,
        max_candidates=max_candidates,
        headless=headless,
    )
    return found[0] if found else None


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
        print(f"[Scraper Warning] Could not scrape reviews: {exc}")
    return reviews
