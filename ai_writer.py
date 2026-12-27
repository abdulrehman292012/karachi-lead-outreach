"""
AI message personalization using the official google-genai SDK (gemini-3.5-flash-lite).
Generates minimal, respectful, natural Pakistani Roman Urdu/English (Hinglish) outreach
as Abdul Rehman (web developer from Karachi) for ALL Pakistani cities & business types.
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


def _strip_banned_phrases(text: str) -> str:
    cleaned = text.strip()
    for phrase in BANNED_AI_WORDS:
        escaped = re.escape(phrase)
        pattern = rf"\b{escaped}\b"
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
    # Clean leftover double spaces, stray punctuation, and empty gaps
    cleaned = re.sub(r"[ \t]+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"([,;:]){2,}", r"\1", cleaned)
    cleaned = re.sub(r"\s+—\s*(?=[,.;:!?]|$)", "", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _detect_template_group(category: str) -> str:
    cat = (category or "").lower()
    if any(k in cat for k in ("school", "academy", "coaching", "college", "tuition")):
        return "school"
    if any(k in cat for k in ("dental", "medical", "clinic", "lab", "hospital", "doctor")):
        return "clinic"
    if any(k in cat for k in ("gym", "fitness", "sports", "crossfit")):
        return "gym"
    if any(k in cat for k in ("cafe", "restaurant", "bakery", "catering", "food", "pizza")):
        return "food"
    if any(k in cat for k in ("salon", "spa", "barber", "boutique", "beauty", "parlor")):
        return "salon"
    return "general"


def _get_group_guidance(group: str) -> Dict[str, str]:
    templates = {
        "school": {
            "tone": "Respectful, formal-friendly, parent/admission-focused",
            "review_focus": "teachers, discipline, environment, or academics",
            "pitch_angle": "parents searching Google for admissions, fees, and timings + soft offer for a free demo homepage",
            "blueprint": "4 Main Sections: 1) Admissions banner, 2) Principal's note / About, 3) Facilities, 4) WhatsApp Inquiry form",
            "theme": "Trustworthy navy blue, clean white, and warm gold accents",
        },
        "clinic": {
            "tone": "Polite, patient/appointment-focused",
            "review_focus": "doctor behavior, cleanliness, or service",
            "pitch_angle": "easy clinic timings and direct appointment booking + soft offer for a free sample",
            "blueprint": "3 Main Sections: 1) Hero with Appointment button, 2) Treatments & Doctor profile, 3) Timings, Reviews & Location map",
            "theme": "Clean medical teal/mint and white",
        },
        "gym": {
            "tone": "Friendly, energetic, motivating",
            "review_focus": "trainers, equipment, or workout vibe",
            "pitch_angle": "online membership plans and class timings + soft offer for a free demo design",
            "blueprint": "3 Main Sections: 1) Hero with Free Trial CTA, 2) Membership Plans & Timings, 3) Trainers, Equipment & Reviews",
            "theme": "Bold dark charcoal with electric lime/orange accent",
        },
        "food": {
            "tone": "Warm, casual, appetizing",
            "review_focus": "a specific dish, taste, or ambiance",
            "pitch_angle": "online menu and direct WhatsApp orders + soft offer for a free demo menu page",
            "blueprint": "3 Main Sections: 1) Hero with Order on WhatsApp, 2) Featured Menu & Photos, 3) Reviews, Timings & Location",
            "theme": "Warm cream, rich espresso/burgundy, and crisp white",
        },
        "salon": {
            "tone": "Friendly, polite, service-focused",
            "review_focus": "specific service, staff behavior, or styling results",
            "pitch_angle": "online service list, rates, and WhatsApp booking + soft offer for a free demo layout",
            "blueprint": "3 Main Sections: 1) Hero with Book on WhatsApp, 2) Services & Rate List, 3) Gallery, Reviews & Timings",
            "theme": "Soft blush/beige, charcoal text, and rose-gold accents",
        },
        "general": {
            "tone": "Professional, polite, trust-focused",
            "review_focus": "specific service quality, staff honesty, or customer experience",
            "pitch_angle": "online listings/catalog that builds client trust + soft offer for a free demo",
            "blueprint": "3 Main Sections: 1) Hero with Direct WhatsApp Contact, 2) Products/Services Catalog, 3) Client Reviews & Location",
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
    portfolio_url: str,
) -> Dict[str, str]:
    name = my_name or "Abdul Rehman"
    group = _detect_template_group(category)
    guide = _get_group_guidance(group)
    rating_bit = f" ({rating} rating)" if rating else ""
    snippet = ""
    if reviews:
        first_rev = _strip_banned_phrases(reviews[0].replace("\n", " "))
        if first_rev:
            snippet = f' — khaas tor par "{first_rev[:70]}" padh kar acha laga'
    portfolio_bit = f" ({portfolio_url})" if portfolio_url else ""

    msg1 = (
        f"Assalam-o-Alaikum! Main {name} hoon, Karachi se web developer. "
        f"Google Maps par {business_name} ({city}) dekha{rating_bit}, log kaafi tareef kar rahe hain{snippet}."
    )
    msg2 = (
        f"Ek chhoti si baat notice ki ke Google par aapki website linked nahi hai ({guide['pitch_angle'].split('+')[0].strip()}). "
        f"Agar aap chahein to main ek free quick demo bana kar share karoon{portfolio_bit}?"
    )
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
) -> Dict[str, str]:
    """
    Returns dict with keys: msg_part1, msg_part2, demo_concept.
    """
    reviews = [r.strip() for r in (reviews or []) if r and r.strip()][:5]
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    my_name = os.getenv("MY_NAME", "").strip() or "Abdul Rehman"
    portfolio_url = os.getenv("MY_PORTFOLIO_URL", "").strip()

    if not api_key or api_key == "your_gemini_api_key_here":
        return _fallback_package(business_name, category, city, rating, reviews, my_name, portfolio_url)

    group = _detect_template_group(category)
    guide = _get_group_guidance(group)
    reviews_block = "\n".join(f"- {r}" for r in reviews) if reviews else "- (Positive Google reviews)"
    portfolio_info = (
        f"If natural, you may mention my portfolio link briefly: {portfolio_url}"
        if portfolio_url
        else "Do not invent any URLs or portfolio links."
    )

    banned_list = ", ".join(f'"{w}"' for w in BANNED_AI_WORDS)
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

Generate EXACTLY 3 parts separated by the exact marker `|||`:

Part 1 — WhatsApp Message 1 (SHORT, 2 sentences max):
- Friendly "Assalam-o-Alaikum" + introduce yourself naturally as "{my_name}, a web developer from Karachi".
- Mention ONE specific REAL detail from the reviews above (never invent facts).
- Minimal, respectful, natural Pakistani Roman Urdu/English (Hinglish).

Part 2 — WhatsApp Message 2 (SHORT, 2 sentences max):
- Politely note their Google Maps profile has no website link.
- Apply the soft pitch angle above + low-pressure free demo/sample offer ending with an easy question (e.g., "share karoon?", "bhejoon?", "kaisa lagega?").
- No prices, no packages, no hard sell. {portfolio_info}

Part 3 — Auto Mini-Demo Concept (EXACTLY 3 short lines in clean English):
- Line 1: Color Theme: {guide['theme']}
- Line 2: {guide['blueprint']}
- Line 3: Quick Hook / CTA: ...

STRICTLY BAN these AI words in ALL parts: {banned_list}.
Do NOT use quotes around messages, markdown bold, hashtags, or more than 1 subtle emoji total.

Output format ONLY:
<Message 1> ||| <Message 2> ||| <3-line Demo Concept>
"""

    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    retry_delays = (1.5, 3.0)
    last_exc: Optional[Exception] = None

    for attempt in range(len(retry_delays) + 1):
        try:
            from google import genai

            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
            )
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
                    fb = _fallback_package(business_name, category, city, rating, reviews, my_name, portfolio_url)
                    return {"msg_part1": m1, "msg_part2": m2, "demo_concept": fb["demo_concept"]}
            break
        except Exception as exc:
            last_exc = exc
            if attempt < len(retry_delays):
                wait_s = retry_delays[attempt]
                print(f"[AI Retry] Gemini attempt {attempt + 1} failed for {business_name}: {exc}. Retrying in {wait_s}s...")
                time.sleep(wait_s)

    if last_exc is not None:
        print(f"[AI Warning] Gemini failed for {business_name}: {last_exc}. Using safe template.")

    return _fallback_package(business_name, category, city, rating, reviews, my_name, portfolio_url)


def build_follow_up_message(business_name: str, category: str, days_ago: int = 3) -> str:
    my_name = os.getenv("MY_NAME", "").strip() or "Abdul Rehman"
    days = max(1, int(days_ago or 3))
    return (
        f"Assalam-o-Alaikum! {my_name} here again — {days} din pehle {business_name} ki website ke baare mein text kiya tha. "
        f"Bas check karna tha ke kya aapko ek chhota sa free sample design dekhna hai? Koi pressure nahi!"
    )


def build_email_subject(business_name: str, category: str) -> str:
    return f"Chhota sa website idea — {business_name}"


def summarize_reviews(reviews: Optional[List[str]]) -> str:
    cleaned = [r.strip().replace("\n", " ") for r in (reviews or []) if r and r.strip()][:5]
    return " | ".join(cleaned)[:500]
