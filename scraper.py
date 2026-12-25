"""
Google Maps lead scraper using Playwright headless Chromium.
Finds Karachi local businesses with NO website listed, Google reviews, and phone/email.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Dict, List, Optional

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

# Default 6 daily Karachi categories
DEFAULT_CATEGORIES = [
    {"category": "Dental Clinic", "query": "Dental Clinic in Karachi"},
    {"category": "Gym / Fitness Center", "query": "Gym Fitness Center in Karachi"},
    {"category": "Cafe / Restaurant", "query": "Cafe Restaurant in Karachi"},
    {"category": "Beauty Salon / Spa", "query": "Beauty Salon Spa in Karachi"},
    {"category": "Real Estate Agency", "query": "Real Estate Agency in Karachi"},
    {"category": "Private School / Academy", "query": "Private School Academy in Karachi"},
]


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
    """
    Returns True if the business HAS a real website URL.
    Returns False if empty.
    """
    return bool((url or "").strip())


def find_lead_for_category(
    query: str,
    category: str,
    is_duplicate_fn: Callable[[str, Optional[str], Optional[str]], bool],
    *,
    max_candidates: int = 18,
    headless: bool = True,
) -> Optional[Dict]:
    """
    Searches Google Maps for `query`, checks candidates, and returns the first
    non-duplicate business with NO website listed, Google reviews, and usable contact info.
    """
    from playwright.sync_api import sync_playwright, TimeoutError as PwTimeout

    maps_url = f"https://www.google.com/maps/search/{query.replace(' ', '+')}?hl=en"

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
            page.goto(maps_url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(3.5)

            # Accept consent if shown
            for btn_text in ("Accept all", "Reject all"):
                btn = page.locator(f"button:has-text('{btn_text}')")
                if btn.count() > 0:
                    try:
                        btn.first.click(timeout=2000)
                        time.sleep(1.5)
                        break
                    except Exception:
                        pass

            # Wait for results feed
            feed = page.locator("div[role='feed']")
            if feed.count() > 0:
                for _ in range(3):
                    try:
                        feed.first.evaluate("el => el.scrollBy(0, 1200)")
                        time.sleep(1.2)
                    except Exception:
                        break

            # Collect unique place URLs
            links = page.locator("a.hfpxzc")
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

                    name_loc = page.locator("h1.DUwDvf")
                    if name_loc.count() == 0:
                        continue
                    name = (name_loc.first.inner_text() or "").strip()
                    if not name:
                        continue

                    # Quick duplicate check before heavy scraping
                    if is_duplicate_fn(name, None, url):
                        continue

                    # Check website button — must have NO website listed
                    website_loc = page.locator("a[data-item-id='authority']")
                    if website_loc.count() > 0:
                        web_href = (website_loc.first.get_attribute("href") or "").strip()
                        if _is_social_or_real_website(web_href):
                            continue

                    # Extract rating & review count
                    rating = ""
                    review_count_str = ""
                    rating_loc = page.locator("div.F7nice span[aria-hidden='true']")
                    if rating_loc.count() > 0:
                        rating = (rating_loc.first.inner_text() or "").strip()
                    rc_loc = page.locator("div.F7nice span[aria-label*='review']")
                    if rc_loc.count() > 0:
                        review_count_str = (rc_loc.first.get_attribute("aria-label") or "").strip()
                    review_count_num = _parse_review_count(review_count_str)

                    # Must have at least 1 Google review
                    if review_count_num < 1 and not rating:
                        continue

                    # Extract phone number
                    phone = ""
                    phone_loc = page.locator("button[data-item-id^='phone:tel:']")
                    if phone_loc.count() > 0:
                        raw_id = phone_loc.first.get_attribute("data-item-id") or ""
                        phone = raw_id.replace("phone:tel:", "").strip()
                        if not phone:
                            phone = (phone_loc.first.get_attribute("aria-label") or "").replace("Phone:", "").strip()

                    # Look for any visible email in the page text
                    body_text = ""
                    try:
                        body_text = page.locator("div[role='main']").first.inner_text(timeout=5000)
                    except Exception:
                        pass
                    email_found = _extract_email(body_text)

                    # Must have either phone or email
                    if not phone and not email_found:
                        continue

                    # Duplicate check by contact
                    if is_duplicate_fn(name, phone or email_found, url):
                        continue

                    # Extract top 3-5 reviews
                    reviews = _scrape_reviews(page)

                    return {
                        "name": name,
                        "category": category,
                        "query": query,
                        "place_url": url,
                        "rating": rating,
                        "review_count": review_count_str or str(review_count_num),
                        "phone": phone,
                        "email": email_found,
                        "reviews": reviews,
                    }
                except PwTimeout:
                    continue
                except Exception:
                    continue
        finally:
            browser.close()

    return None


def _scrape_reviews(page, max_reviews: int = 5) -> List[str]:
    reviews: List[str] = []
    try:
        rev_tab = page.locator("button[role='tab']:has-text('Reviews')")
        if rev_tab.count() > 0:
            rev_tab.first.click(timeout=5000)
            time.sleep(2.2)

        # Expand "More" buttons if present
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
    except Exception:
        pass
    return reviews
