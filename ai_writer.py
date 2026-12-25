"""
AI message personalization using the official google-genai SDK (gemini-3.5-flash-lite).
Generates:
  1. msg_part1 — Friendly Assalam-o-Alaikum + Abdul Rehman intro + specific review compliment
  2. msg_part2 — Soft missing-website note + free demo/sample offer + low-pressure question
  3. demo_concept — Short 3-line Suggested Website Idea (color theme + 3 main sections)
"""
from __future__ import annotations

import os
import re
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
        cleaned = re.sub(re.escape(phrase), "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _fallback_package(
    business_name: str,
    category: str,
    rating: str,
    reviews: List[str],
    my_name: str,
    portfolio_url: str,
) -> Dict[str, str]:
    name = my_name or "Abdul Rehman"
    rating_bit = f" ({rating} rating)" if rating else ""
    snippet = ""
    if reviews:
        first_rev = reviews[0].replace("\n", " ").strip()
        snippet = f' — khaas tor par ek review mein "{first_rev[:70]}" padh kar acha laga'
    is_school = any(k in category.lower() for k in ("school", "academy", "college", "tuition"))
    if is_school:
        msg1 = (
            f"Assalam-o-Alaikum! Main {name} hoon, Karachi se ek web developer. "
            f"Google Maps par {business_name} ke parent reviews parh raha tha{rating_bit} — teachers aur discipline ke baare mein kaafi achi feedback hai{snippet}."
        )
        portfolio_bit = f" (kaam yahan dekh sakte hain: {portfolio_url})" if portfolio_url else ""
        msg2 = (
            f"Aaj kal parents Google par admissions, timings, aur fee details sabse pehle search karte hain, aur Maine notice kiya ke aapki website listed nahi hai. "
            f"Agar munasib lage to main {business_name} ke liye ek chhota sa free demo homepage idea share kar doon{portfolio_bit} — bhejoon?"
        )
        demo = (
            "Color Theme: Trustworthy navy blue, clean white, and warm gold accents.\n"
            "4 Main Sections: 1) Admissions Open banner, 2) Principal's Note / About, 3) Facilities & Academics, 4) WhatsApp Inquiry Form.\n"
            "Quick Hook / CTA: Quick Admission & Fee Inquiry on WhatsApp."
        )
        return {"msg_part1": msg1, "msg_part2": msg2, "demo_concept": demo}

    msg1 = (
        f"Assalam-o-Alaikum! Main {name} hoon, Karachi se web developer. "
        f"Abhi Google Maps par {business_name} dekha{rating_bit}, log aapki service ki kaafi tareef kar rahe hain{snippet}."
    )
    portfolio_bit = f" (kaam yahan dekh sakte hain: {portfolio_url})" if portfolio_url else ""
    msg2 = (
        f"Ek chhoti si baat notice ki ke Google Maps par aapki website linked nahi hai. "
        f"Agar aap chahein to main {business_name} ke liye ek quick free sample design idea bhej doon{portfolio_bit} — kaisa lagega?"
    )
    demo = (
        f"Theme: Clean modern white & accent tone suited for a {category}.\n"
        f"Sections: 1) Hero banner with WhatsApp booking button, 2) Top services/menu showcase, 3) Google reviews & Karachi location map.\n"
        f"Goal: Mobile-fast layout so walk-in & Google Maps visitors message directly on WhatsApp."
    )
    return {"msg_part1": msg1, "msg_part2": msg2, "demo_concept": demo}


def generate_lead_package(
    *,
    business_name: str,
    category: str,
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
        return _fallback_package(business_name, category, rating, reviews, my_name, portfolio_url)

    reviews_block = "\n".join(f"- {r}" for r in reviews) if reviews else "- (Positive Google reviews)"
    portfolio_info = (
        f"If natural, you may mention my portfolio link briefly: {portfolio_url}"
        if portfolio_url
        else "Do not invent any URLs or portfolio links."
    )

    is_school = any(k in category.lower() for k in ("school", "academy", "college", "tuition"))
    if is_school:
        category_specific_rules = f"""
SPECIAL SCHOOL / ACADEMY RULES:
- Keep the tone slightly more respectful and formal-friendly (still warm, natural Pakistani Roman Urdu/English — zero robotic words).
- Address them respectfully (e.g., "Assalam-o-Alaikum" and polite phrasing like "munasib lage to", "agar aap chahein to").
- Reference ONE real detail from parent reviews above (teachers, discipline, environment, or academics).
- In Part 2, softly highlight that parents search Google for admissions, timings, and fee details, and offer a quick free demo homepage.
- For Part 3 (Website Blueprint), include these EXACT 4 sections:
  1) Admissions banner, 2) Principal's note / About, 3) Facilities, 4) WhatsApp Inquiry form.
"""
    else:
        category_specific_rules = ""

    prompt = f"""You are {my_name}, a real freelance web developer from Karachi, Pakistan, texting a local business owner on WhatsApp.

Business Details:
- Name: {business_name}
- Category: {category}
- Google Rating: {rating or "N/A"} ({review_count or "some"} reviews)
- Top Google Reviews:
{reviews_block}

Generate EXACTLY 3 parts separated by the exact marker `|||`:

Part 1 — WhatsApp Message 1 (2 sentences max):
- Warm greeting ("Assalam-o-Alaikum" or "Salam") + introduce yourself naturally as "{my_name}", a web developer from Karachi.
- Mention ONE specific REAL detail from the reviews above (dish, doctor, trainer, service, staff behavior, or ambiance). Do not fabricate facts.
- Natural casual Pakistani Roman Urdu/English (Hinglish). No robotic buzzwords.

Part 2 — WhatsApp Message 2 (2 sentences max):
- Politely note their Google Maps profile has no website link.
- Soft low-pressure offer to share a quick free sample/demo design.
- End with an easy question (e.g., "bhejoon?", "kaisa lagega?", "share karoon?"). Never include prices, packages, or hard sell. {portfolio_info}

Part 3 — Auto Mini-Demo Concept (EXACTLY 3 short lines in clean English, for Abdul Rehman's internal build guide if client replies):
- Line 1: Color Theme: ...
- Line 2: 3 Main Sections: ...
- Line 3: Quick Hook / CTA: ...
{category_specific_rules}
STRICTLY BAN these AI words in ALL parts: "elevate", "seamless", "digital presence", "I hope this email finds you well", "I hope this message finds you well", "revolutionize", "online presence", "transform your business".
Do NOT use quotes around the messages, markdown bold, hashtags, or more than 1 subtle emoji total.

Output format ONLY:
<Message 1> ||| <Message 2> ||| <3-line Demo Concept>
"""

    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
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
                fallback = _fallback_package(business_name, category, rating, reviews, my_name, portfolio_url)
                return {"msg_part1": m1, "msg_part2": m2, "demo_concept": fallback["demo_concept"]}
    except Exception as exc:
        print(f"[AI Warning] Gemini failed for {business_name}: {exc}. Using safe template.")

    return _fallback_package(business_name, category, rating, reviews, my_name, portfolio_url)


def build_follow_up_message(business_name: str, category: str) -> str:
    my_name = os.getenv("MY_NAME", "").strip() or "Abdul Rehman"
    return (
        f"Assalam-o-Alaikum! {my_name} here again — 3 din pehle {business_name} ki website ke baare mein text kiya tha. "
        f"Bas check karna tha ke kya aapko ek chhota sa free sample design dekhna hai? Koi pressure nahi!"
    )


def build_email_subject(business_name: str, category: str) -> str:
    return f"Chhota sa website idea — {business_name}"


def summarize_reviews(reviews: Optional[List[str]]) -> str:
    cleaned = [r.strip().replace("\n", " ") for r in (reviews or []) if r and r.strip()][:5]
    return " | ".join(cleaned)[:500]
