"""
Page Classifier — Rule-based category and trust scoring.

Classifies crawled pages into MITS-specific categories using URL patterns
and content keywords. Assigns trust scores based on source reliability.
"""

import re
import logging
from typing import Dict, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# ── URL-based Classification Rules ───────────────────────
URL_CATEGORY_MAP = [
    (r"/placement|/tnp|/training", "placement"),
    (r"/admission|/counsell|/fee", "admissions"),
    (r"/hostel|/mess|/accommodation", "hostel"),
    (r"/faculty|/faculty-profile", "faculty"),
    (r"/department|/dept|/exam|/result|/syllabus|/academic", "academics"),
    (r"/scholarship|/freeship", "scholarship"),
    (r"/notice|/circular|/announcement", "notices"),
    (r"/library", "library"),
    (r"/noc|/bonafide|/certificate", "noc"),
    (r"/about|/administration|/director|/dean", "general"),
    (r"/research|/publication", "research"),
    (r"/event|/workshop|/seminar", "events"),
]

# ── Department Extraction ────────────────────────────────
DEPARTMENT_URL_MAP = [
    (r"/cse|/computer-science", "cse"),
    (r"/iot|/artificial-intelligence|/ai", "iot_ai"),
    (r"/ece|/electronics-communication", "ece"),
    (r"/eee|/electrical", "eee"),
    (r"/mech|/mechanical", "mechanical"),
    (r"/civil", "civil"),
    (r"/it|/information-technology", "it"),
    (r"/biotech", "biotech"),
    (r"/mba|/management", "mba"),
    (r"/mca", "mca"),
]

# ── Trust Score Rules ────────────────────────────────────
TRUST_RULES = {
    "official_domain": 0.9,    # mitsgwalior.in pages
    "notice_page": 0.95,       # Official notices
    "uploaded_doc": 0.85,      # Admin-uploaded documents
    "scraped_page": 0.7,       # General scraped content
    "external": 0.4,           # External references
}


def classify_page(url: str, text: str = "", filename: str = "") -> Dict:
    """
    Classify a page/document into category with trust score.

    Args:
        url: Source URL
        text: Page text content (for keyword fallback)
        filename: Original filename (for uploaded docs)

    Returns:
        {
            "category": "placement",
            "department": "cse" | None,
            "trust_score": 0.9,
            "source_type": "website" | "document" | "notice",
        }
    """
    url_lower = url.lower() if url else ""
    text_lower = text[:500].lower() if text else ""

    # Determine category from URL
    category = "general"
    for pattern, cat in URL_CATEGORY_MAP:
        if re.search(pattern, url_lower):
            category = cat
            break

    # Fallback: keyword-based classification from content
    if category == "general" and text_lower:
        category = _classify_from_content(text_lower)

    # Extract department
    department = None
    for pattern, dept in DEPARTMENT_URL_MAP:
        if re.search(pattern, url_lower) or re.search(pattern, text_lower):
            department = dept
            break

    # Calculate trust score
    trust_score = _calculate_trust(url_lower, category, filename)

    # Determine source type
    source_type = "website"
    if filename:
        source_type = "document"
    if "notice" in url_lower or "circular" in url_lower:
        source_type = "notice"

    return {
        "category": category,
        "department": department,
        "trust_score": trust_score,
        "source_type": source_type,
    }


def _classify_from_content(text: str) -> str:
    """Fallback classification using content keywords."""
    keyword_scores = {
        "placement": ["placement", "company", "package", "recruit", "ctc"],
        "admissions": ["admission", "cutoff", "eligibility", "counselling", "fee", "fees", "tuition"],
        "academics": ["syllabus", "exam", "result", "semester", "attendance"],
        "hostel": ["hostel", "mess", "warden", "room allotment"],
        "scholarship": ["scholarship", "freeship", "fee waiver"],
        "faculty": ["professor", "faculty", "hod", "dean", "teacher"],
    }

    best = "general"
    best_score = 0
    for cat, keywords in keyword_scores.items():
        score = sum(1 for kw in keywords if kw in text)
        if score > best_score:
            best = cat
            best_score = score
    return best


def _calculate_trust(url: str, category: str, filename: str) -> float:
    """Calculate trust score based on source reliability."""
    if filename:
        return TRUST_RULES["uploaded_doc"]
    if "mitsgwalior" in url:
        if "notice" in url or "circular" in url:
            return TRUST_RULES["notice_page"]
        return TRUST_RULES["official_domain"]
    if url:
        return TRUST_RULES["scraped_page"]
    return TRUST_RULES["external"]
