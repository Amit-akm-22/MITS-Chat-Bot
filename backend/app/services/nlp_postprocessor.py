"""
NLP Post-processor — Response Cleaning, Validation, and Fallback Enrichment.

Handles:
1. Cleaning JSON artifacts and unescaped quotes from streaming / LLM generation.
2. Enriching "I don't have that information" fallback responses with actionable
   official MITS contacts and portal links based on intent.
3. Validating and formatting Markdown hyperlinks, bullet points, and tables.
4. Enforcing no-redirect rules and clean official persona.
"""

import re
import logging
from typing import Dict, Any, Optional, List

logger = logging.getLogger(__name__)

# Fallback assistance directory by topic/intent
OFFICIAL_CONTACT_ASSISTANCE = {
    "admissions": (
        "\n\n📌 **Need more help?**\n"
        "- Official Admissions Portal: [MITS Admissions](https://web.mitsgwalior.in)\n"
        "- Admissions Cell: `admission@mitsgwalior.in` | Phone: 0751-2409354"
    ),
    "fees": (
        "\n\n📌 **Fee Payment & Accounts Assistance:**\n"
        "- Student IMS Portal: [MITS IMS Portal](https://ims.mitsgwalior.in)\n"
        "- Accounts Section: Visit Administrative Block, Ground Floor or email `accounts@mitsgwalior.in`"
    ),
    "academics": (
        "\n\n📌 **Academic & Exam Assistance:**\n"
        "- Academic Calendar & Schemes: [MITS Academics](https://web.mitsgwalior.in)\n"
        "- Exam Cell & Results: Visit Examination Section, Main Campus"
    ),
    "hostel": (
        "\n\n📌 **Hostel Administration:**\n"
        "- Chief Warden Office: Boys & Girls Hostel Office, MITS Campus\n"
        "- Official Portal: [MITS Hostel Facilities](https://web.mitsgwalior.in)"
    ),
    "placement": (
        "\n\n📌 **Training & Placement Cell (T&P):**\n"
        "- T&P Office: Placement Block, MITS Gwalior\n"
        "- Email: `tnp@mitsgwalior.in`"
    ),
    "faculty": (
        "\n\n📌 **Faculty & Department Directory:**\n"
        "- Full departmental profiles: [MITS Department Directory](https://web.mitsgwalior.in)\n"
        "- For IMS/Moodle support: Contact Shri. Atul Chauhan | Phone: 07512409304 | `ims@mitsgwalior.in`"
    ),
    "noc": (
        "\n\n📌 **NOC & Approvals:**\n"
        "- Official NbN Portal: [MITS NbN Portal](https://nbn.mitsgwalior.in)\n"
        "- Inquiries: Contact your respective Department HOD or Academic Section."
    ),
    "no_dues": (
        "\n\n📌 **No-Dues Clearance:**\n"
        "- Official NbN Portal: [MITS NbN Portal](https://nbn.mitsgwalior.in)\n"
        "- Inquiries: Central Library, Accounts Section, and Department Labs."
    ),
    "bonafide": (
        "\n\n📌 **Bonafide Certificates:**\n"
        "- Official NbN Portal: [MITS NbN Portal](https://nbn.mitsgwalior.in)\n"
        "- Inquiries: Student Section / Registrar Office, Administrative Block."
    ),
    "scholarship": (
        "\n\n📌 **Scholarships & Financial Aid:**\n"
        "- Scholarship forms & information: [MITS Official Portal](https://web.mitsgwalior.in)\n"
        "- Student Welfare / Administrative Office: Main Block, MITS Gwalior"
    ),
    "general": (
        "\n\n📌 **Need Help?**\n"
        "- Official Website: [web.mitsgwalior.in](https://web.mitsgwalior.in)\n"
        "- IMS/Moodle Support: Shri. Atul Chauhan | `ims@mitsgwalior.in` | Phone: 07512409304\n"
        "- Administrative Office: MITS Gwalior, Gole Ka Mandir, Gwalior – 474 005"
    ),
}

GENERIC_HELP = (
    "\n\n📌 **For official inquiries:** Please visit the official portal at "
    "[web.mitsgwalior.in](https://web.mitsgwalior.in) or contact the MITS administrative office."
)


def clean_json_artifacts(text: str) -> str:
    """Strip JSON envelope leakages and stray serialization tokens."""
    if not text:
        return ""

    cleaned = text.strip()

    # Strip opening {"answer": " or similar wrappers
    cleaned = re.sub(r'^\s*\{\s*"answer"\s*:\s*"', '', cleaned)
    
    # Strip trailing quotes or JSON attributes (e.g. '",\n  "confidence": 0.85\n}')
    cleaned = re.sub(r'",\s*"confidence".*$', '', cleaned, flags=re.DOTALL)
    cleaned = re.sub(r'",\s*"sources_used".*$', '', cleaned, flags=re.DOTALL)
    cleaned = re.sub(r'"\s*\}\s*$', '', cleaned)

    # Unescape escaped quotes
    cleaned = cleaned.replace('\\"', '"').replace('\\n', '\n')

    # Remove any trailing unmatched quote
    if cleaned.endswith('"') and not cleaned.startswith('"'):
        cleaned = cleaned[:-1].strip()

    return cleaned


def sanitize_markdown(text: str) -> str:
    """Ensure markdown elements (links, bold markers, lists) are well-formed."""
    if not text:
        return ""

    # Remove repeated trailing punctuation or spaces
    cleaned = re.sub(r'[\r\t]+', ' ', text)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)

    # Fix unclosed bold tags at the very end
    if cleaned.count('**') % 2 != 0:
        cleaned += '**'

    # Filter out internal file name leaks (e.g. 'see faculty_profiles.md')
    cleaned = re.sub(r'\b(see|refer to)\s+[a-zA-Z0-9_\-]+\.md\b', 'refer to official college records', cleaned, flags=re.IGNORECASE)

    return cleaned.strip()


def postprocess_response(
    answer: str,
    intent: str = "general",
    confidence: float = 0.5,
    query_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Master Post-NLP processing entry point:
    1. Removes JSON artifacts and cleaning tokens
    2. Sanitizes Markdown formatting and links
    3. Transforms unhelpful fallback responses by injecting official portal & office resources
    """
    cleaned = clean_json_artifacts(answer)
    cleaned = sanitize_markdown(cleaned)

    # Check if the answer is a low-confidence / clarification response.
    # NOTE: We no longer check for "I don't have that specific information"
    # because the LLM/fallback now asks a clarifying question instead.
    is_clarification = (
        "could you clarify" in cleaned.lower()
        or "could you tell me" in cleaned.lower()
        or "could you let me know" in cleaned.lower()
        or "i want to make sure" in cleaned.lower()
    )
    is_fallback = (
        "no matching chunks" in cleaned.lower()
        or confidence < 0.25
    )

    # For plain low-confidence dead-end fallbacks (not clarifying questions),
    # append the most relevant contact block so the user has somewhere to go.
    if is_fallback and not is_clarification:
        topic_lower = intent.lower() if intent else "general"
        if query_info and query_info.get("focus_topic"):
            focus = query_info["focus_topic"].lower()
            for key in OFFICIAL_CONTACT_ASSISTANCE:
                if key in focus:
                    topic_lower = key
                    break

        assistance = OFFICIAL_CONTACT_ASSISTANCE.get(topic_lower, GENERIC_HELP)
        if assistance not in cleaned:
            cleaned = cleaned.rstrip(".") + "." + assistance

    return {
        "clean_answer": cleaned,
        "is_fallback": is_fallback or is_clarification,
    }

