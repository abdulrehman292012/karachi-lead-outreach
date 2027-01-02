"""
AI message personalization using the official google-genai SDK.
Supports:
  - Pakistan leads (`language="hinglish"`): natural, respectful Pakistani Roman Urdu/English
  - International leads (`language="english"`): clean, warm English for UK / Canada / USA / AU / UAE owners
  - Verified Web Job requests (`channel="web_job"`): concise English proposal referencing the exact post
  - Up to 4 portfolio links via `MY_PORTFOLIO_URLS` (comma-separated) or `MY_PORTFOLIO_URL`
"""
from __future__ import annotations

import os
import re
import time
from typing import Dict, List, Optional

BANNED_AI_WORDS = [
    "elevate",
    "seamless",
    "digital presence",
    "i hope this email finds you well",
    "i hope this message finds you well",
    "revolutionize",
    "online presence",
    "transform your business",
    "game-changer",
    "unlock your potential",
]


def _get_portfolio_urls() -> List[str]:
    multi = os.getenv("MY_PORTFOLIO_URLS", "").strip()
    single = os.getenv("MY_PORTFOLIO_URL", "").strip()
    raw = multi or single
    if not raw:
        return []
    return [u.strip() for u in re.split(r"[\n,;]+", raw) if u.strip()][:4]


def _strip_banned_phrases(text: str) -> str:
    cleaned = text.strip()
    for phrase in BANNED_AI_WORDS:
        pattern = re.compile(rf"\b{re.escape(phrase)}\b", flags=re.IGNORECASE)
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.!?;:])", r"\1", cleaned)
    cleaned = re.sub(r"([,.!?]){2,}", r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"^[,\s.\-:;]+", "", cleaned)
    return cleaned.strip()


def _detect_template_group(category: str) -> str:
    cat = (category or "").lower()
    if any(k in cat for k in ("school", "academy", "coaching", "college", "tuition", "preschool", "daycare")):
        return "school"
    if any(k in cat for k in ("dental", "medical", "clinic", "lab", "hospital", "doctor", "physio", "vet", "eye")):
        return "clinic"
    if any(k in cat for k in ("gym", "fitness", "sports", "crossfit", "yoga", "pilates", "martial")):
        return "gym"
    if any(k in cat for k in ("cafe", "restaurant", "bakery", "catering", "food", "pizza", "dessert", "butcher")):
        return "food"
    if any(k in cat for k in ("salon", "spa", "barber", "boutique", "beauty", "nail", "tailor", "jewelry")):
        return "salon"
    return "general"


def _get_group_guidance(group: str) -> Dict[str, str]:
    templates = {
        "school": {
            "tone": "Respectful, formal-friendly, parent/admission-focused",
            "review_focus": "teachers, discipline, environment, or academics",
            "pitch_angle": "parents searching Google for admissions, fees, and timings + soft offer for a free demo homepage",
            "blueprint": "4 Main Sections: 1) Admissions banner, 2) Principal's note / About, 3) Facilities, 4) Inquiry form",
            "theme": "Trustworthy navy blue, clean white, and warm gold accents",
        },
        "clinic": {
            "tone": "Polite, patient/appointment-focused",
            "review_focus": "doctor behavior, cleanliness, or service",
            "pitch_angle": "easy timings and direct appointment booking + soft offer for a free sample",
            "blueprint": "3 Main Sections: 1) Hero with Appointment button, 2) Treatments & Practitioner profile, 3) Timings, Reviews & Map",
            "theme": "Clean medical teal/mint and white",
        },
        "gym": {
            "tone": "Friendly, energetic, motivating",
            "review_focus": "trainers, equipment, or workout vibe",
            "pitch_angle": "membership plans and class timings online + soft offer for a free demo design",
            "blueprint": "3 Main Sections: 1) Hero with Free Trial CTA, 2) Membership Plans & Timings, 3) Trainers, Equipment & Reviews",
            "theme": "Bold dark charcoal with electric lime/orange accent",
        },
        "food": {
            "tone": "Warm, casual, appetizing",
            "review_focus": "a specific dish, taste, or ambiance",
            "pitch_angle": "online menu and direct orders/bookings + soft offer for a free demo menu page",
            "blueprint": "3 Main Sections: 1) Hero with Order/Book button, 2) Featured Menu & Photos, 3) Reviews, Timings & Location",
            "theme": "Warm cream, rich espresso/burgundy, and crisp white",
        },
        "salon": {
            "tone": "Friendly, polite, service-focused",
            "review_focus": "specific service, staff behavior, or styling results",
            "pitch_angle": "service list, rates, and easy booking + soft offer for a free demo layout",
            "blueprint": "3 Main Sections: 1) Hero with Book Now CTA, 2) Services & Rate List, 3) Gallery, Reviews & Timings",
            "theme": "Soft blush/beige, charcoal text, and rose-gold accents",
        },
        "general": {
            "tone": "Professional, polite, trust-focused",
            "review_focus": "specific service quality, staff honesty, or customer experience",
            "pitch_angle": "a clean service/product showcase that builds local trust + soft offer for a free demo",
            "blueprint": "3 Main Sections: 1) Hero with Direct Contact/Quote button, 2) Services/Catalog, 3) Customer Reviews & Map",
            "theme": "Clean modern slate blue, white, and subtle accent",
        },
    }
    return templates[group]


def _fallback_package(
    business_name: str,
    category: str,
    city: str,
    rating: str,
    reviews: List[str],
    my_name: str,
    portfolio_urls: List[str],
    language: str,
    is_job: bool,
) -> Dict[str, str]:
    name = my_name or "Abdul Rehman"
    group = _detect_template_group(category)
    guide = _get_group_guidance(group)
    rating_bit = f" ({rating})" if rating else ""
    snippet = ""
    if reviews:
        first_rev = _strip_banned_phrases(reviews[0].replace("\n", " ").strip())
        if first_rev:
            snippet = first_rev[:80]
    links_text = f" Here are a few examples of my work: {' | '.join(portfolio_urls)}" if portfolio_urls else ""

    if is_job:
        msg1 = f"Hi! I'm {name}, a freelance web developer. I just saw your post ({business_name}) and would love to help build this cleanly and fast."
        msg2 = f"I specialize in modern mobile-friendly websites and landing pages.{links_text} Would you like me to share a quick layout idea for your project?"
        demo = f"Color Theme: Clean modern match for project brief\n3 Main Sections: 1) Hero & clear CTA, 2) Core features/offerings, 3) Trust/contact section\nQuick Hook: Fast turnaround + mobile-first build"
        return {"msg_part1": msg1, "msg_part2": msg2, "demo_concept": demo}

    if language == "english":
        compliment = f' — especially the note about "{snippet}"' if snippet else ""
        msg1 = f"Hi {business_name} team! I'm {name}, a web developer. I came across your {category.lower()} in {city} on Google Maps{rating_bit} and really liked your reviews{compliment}."
        msg2 = f"I noticed you don't have a standalone website linked yet. If you're open to it, I'd be happy to put together a quick free homepage mockup for you — no pressure at all!{links_text}"
        demo = (
            f"Color Theme: {guide['theme']}\n"
            f"{guide['blueprint']}\n"
            f"Quick Hook / CTA: Easy mobile booking/inquiry for {city} customers"
        )
        return {"msg_part1": msg1, "msg_part2": msg2, "demo_concept": demo}

    # Pakistan Hinglish fallback
    pk_snippet = f' — khaas tor par "{snippet}" padh kar acha laga' if snippet else ""
    pk_links = f" (examples: {' , '.join(portfolio_urls[:2])})" if portfolio_urls else ""
    msg1 = f"Assalam-o-Alaikum! Main {name} hoon, Karachi se web developer. Google Maps par {business_name} ({city}) dekha{rating_bit}, log kaafi tareef kar rahe hain{pk_snippet}."
    msg2 = f"Ek chhoti si baat notice ki ke Google par aapki website linked nahi hai. Agar aap chahein to main ek free quick demo bana kar share karoon{pk_links}?"
    demo = (
        f"Color Theme: {guide['theme']}\n"
        f"{guide['blueprint']}\n"
        f"Quick Hook / CTA: Direct WhatsApp inquiry button for {city} clients"
    )
    return {"msg_part1": msg1, "msg_part2": msg2, "demo_concept": demo}


def generate_lead_package(
    *,
    business_name: str,
    category: str,
    city: str = "Pakistan",
    rating: str = "",
    review_count: str = "",
    reviews: Optional[List[str]] = None,
    language: str = "hinglish",
    is_job: bool = False,
) -> Dict[str, str]:
    reviews = [r.strip() for r in (reviews or []) if r and r.strip()][:5]
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    my_name = os.getenv("MY_NAME", "").strip() or "Abdul Rehman"
    portfolio_urls = _get_portfolio_urls()
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"

    if not api_key or api_key == "your_gemini_api_key_here":
        return _fallback_package(business_name, category, city, rating, reviews, my_name, portfolio_urls, language, is_job)

    group = _detect_template_group(category)
    guide = _get_group_guidance(group)
    reviews_block = "\n".join(f"- {r}" for r in reviews) if reviews else "- (No extra review text)"
    banned_list = ", ".join(f'"{w}"' for w in BANNED_AI_WORDS)

    if portfolio_urls:
        portfolio_info = "You may briefly include these real portfolio links naturally: " + ", ".join(portfolio_urls)
    else:
        portfolio_info = "Do NOT invent any URLs or portfolio links."

    if is_job:
        prompt = f"""You are {my_name}, a real freelance web developer applying to a verified client post asking for a website.

Post Details:
- Title: {business_name}
- Source: {category}
- Brief:
{reviews_block}

Generate EXACTLY 3 parts separated by `|||`:
Part 1 (2 sentences max, friendly crisp English): Greeting + introduce yourself as {my_name} + reference ONE specific requirement from the brief above.
Part 2 (2 sentences max, friendly English): Briefly mention you can build it clean and mobile-first + offer a quick free wireframe/sample idea + low-pressure question. {portfolio_info}
Part 3 (3 short lines in English): Color Theme / 3 Main Sections / Quick Hook tailored to the post.

STRICTLY BAN these AI words: {banned_list}. No quotes, markdown bold, or hashtags.
Output format ONLY: <Part 1> ||| <Part 2> ||| <Part 3>
"""
    elif language == "english":
        prompt = f"""You are {my_name}, a real freelance web developer texting/emailing a small local business owner in {city}.

Business Details:
- Name: {business_name}
- Category: {category}
- Location: {city}
- Google Rating: {rating or "N/A"} ({review_count or "some"} reviews)
- Top Google Reviews:
{reviews_block}

Generate EXACTLY 3 parts separated by `|||`:
Part 1 (SHORT, 2 sentences max, natural friendly English — NO corporate fluff): Greeting + introduce yourself as {my_name}, a web developer + compliment ONE real specific detail from the reviews above (never invent facts).
Part 2 (SHORT, 2 sentences max, natural English): Politely note they don't have a standalone website linked on Google Maps + soft offer to share a quick free homepage mockup + low-pressure question. No prices or hard sell. {portfolio_info}
Part 3 (EXACTLY 3 short lines in English):
- Color Theme: {guide['theme']}
- {guide['blueprint']}
- Quick Hook / CTA: ...

STRICTLY BAN these AI words: {banned_list}. No quotes, markdown bold, or hashtags. Max 1 subtle emoji total.
Output format ONLY: <Part 1> ||| <Part 2> ||| <Part 3>
"""
    else:
        prompt = f"""You are {my_name}, a real freelance web developer from Karachi, Pakistan, texting a local business owner in {city} on WhatsApp.

Business Details:
- Name: {business_name}
- Category: {category}
- City: {city}, Pakistan
- Google Rating: {rating or "N/A"} ({review_count or "some"} reviews)
- Top Google Reviews:
{reviews_block}

TAILORED TEMPLATE STYLE ({group.upper()}):
- Tone: {guide['tone']}
- Specific review detail to mention: {guide['review_focus']}
- Soft pitch angle for Message 2: {guide['pitch_angle']}
- Blueprint for Part 3: {guide['blueprint']} (Theme: {guide['theme']})

Generate EXACTLY 3 parts separated by `|||`:
Part 1 (SHORT, 2 sentences max): Friendly "Assalam-o-Alaikum" + introduce yourself as "{my_name}, a web developer from Karachi" + ONE real specific detail from the reviews above in natural Pakistani Roman Urdu/English (Hinglish).
Part 2 (SHORT, 2 sentences max): Politely note their Google Maps profile has no website link + apply the soft pitch angle + low-pressure free demo offer ending with an easy question. No prices or hard sell. {portfolio_info}
Part 3 (EXACTLY 3 short lines in clean English):
- Color Theme: {guide['theme']}
- {guide['blueprint']}
- Quick Hook / CTA: ...

STRICTLY BAN these AI words: {banned_list}. No quotes, markdown bold, or hashtags. Max 1 subtle emoji total.
Output format ONLY: <Part 1> ||| <Part 2> ||| <Part 3>
"""

    from google import genai

    last_exc: Optional[Exception] = None
    for attempt, delay in enumerate((0.0, 1.5, 3.0), start=1):
        if delay:
            time.sleep(delay)
        try:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(model=model_name, contents=prompt)
            raw = (response.text or "").strip().strip('"').strip("'")
            parts = [p.strip().strip('"') for p in raw.split("|||")]
            if len(parts) >= 3:
                m1 = _strip_banned_phrases(parts[0])
                m2 = _strip_banned_phrases(parts[1])
                demo = _strip_banned_phrases(parts[2])
                if m1 and m2:
                    return {"msg_part1": m1, "msg_part2": m2, "demo_concept": demo}
            if len(parts) == 2:
                m1 = _strip_banned_phrases(parts[0])
                m2 = _strip_banned_phrases(parts[1])
                if m1 and m2:
                    fb = _fallback_package(business_name, category, city, rating, reviews, my_name, portfolio_urls, language, is_job)
                    return {"msg_part1": m1, "msg_part2": m2, "demo_concept": fb["demo_concept"]}
            break
        except Exception as exc:
            last_exc = exc
            print(f"[AI Warning] Attempt {attempt}/3 failed for {business_name}: {exc}")

    if last_exc:
        print(f"[AI Warning] Falling back to safe template for {business_name}.")
    return _fallback_package(business_name, category, city, rating, reviews, my_name, portfolio_urls, language, is_job)


def build_follow_up_message(business_name: str, category: str, days_ago: int = 3) -> str:
    my_name = os.getenv("MY_NAME", "").strip() or "Abdul Rehman"
    days_n = max(1, int(days_ago or 3))
    return (
        f"Assalam-o-Alaikum! {my_name} here again — {days_n} din pehle {business_name} ki website ke baare mein text kiya tha. "
        f"Bas check karna tha ke kya aapko ek chhota sa free sample design dekhna hai? Koi pressure nahi!"
    )


def build_email_subject(business_name: str, category: str, language: str = "hinglish") -> str:
    if language == "english":
        return f"Quick website idea for {business_name}"
    return f"Chhota sa website idea — {business_name}"


def summarize_reviews(reviews: Optional[List[str]]) -> str:
    cleaned = [r.strip().replace("\n", " ") for r in (reviews or []) if r and r.strip()][:5]
    return " | ".join(cleaned)[:500]
