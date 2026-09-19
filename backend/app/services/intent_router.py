"""
Rule-based Intent Router — zero-latency keyword/regex classification.

Why rule-based instead of LLM:
- Phi-4 Mini misclassified "NOC" as "Non Official Certificate"
- Rule-based is 100% reliable for a known college domain
- Zero latency vs 1-2s for LLM classification
- Easily auditable and extensible by admin
"""

import re
import logging
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)

# ── Intent Definitions ───────────────────────────────────
# Each intent has keywords and optional regex patterns.
# Ordered by priority (first match wins for ambiguous queries).

INTENT_RULES: Dict[str, Dict] = {
    "noc": {
        "keywords": [
            "noc", "nbn", "no objection", "bonafide", "bona fide",
            "no dues", "approval letter", "migration certificate",
            "character certificate", "transfer certificate",
        ],
        "patterns": [r"\bnoc\b", r"\bnbn\b"],
    },
    "placement": {
        "keywords": [
            "placement", "tnp", "package", "company", "recruit",
            "internship", "offer letter", "campus drive", "hiring",
            "lpa", "ctc", "salary", "interview", "aptitude",
            "pre-placement", "ppo", "dream", "super dream",
        ],
        "patterns": [r"\bplacement\b", r"\btnp\b"],
    },
    "admissions": {
        "keywords": [
            "admission", "jee", "cutoff", "cut-off", "counselling",
            "counseling", "seat", "intake", "entrance", "eligibility",
            "application form", "fee structure", "merit list",
        ],
        "patterns": [r"\badmission\b"],
    },
    "academics": {
        "keywords": [
            "syllabus", "exam", "result", "cgpa", "sgpa", "backlog",
            "attendance", "timetable", "time table", "semester",
            "assignment", "internal", "external", "revaluation",
            "grade", "marks", "passing", "credit", "course",
        ],
        "patterns": [],
    },
    "hostel": {
        "keywords": [
            "hostel", "mess", "room", "warden", "accommodation",
            "boys hostel", "girls hostel", "mess menu", "laundry",
            "hostel fee", "allotment",
        ],
        "patterns": [],
    },
    "scholarship": {
        "keywords": [
            "scholarship", "freeship", "fee waiver", "financial aid",
            "stipend", "sc/st", "obc", "minority", "merit scholarship",
        ],
        "patterns": [],
    },
    "faculty": {
        "keywords": [
            "professor", "faculty", "hod", "dean", "teacher",
            "department head", "staff", "director", "principal",
        ],
        "patterns": [],
    },
    "library": {
        "keywords": [
            "library", "book", "journal", "e-resource", "digital library",
            "library card", "issue", "return",
        ],
        "patterns": [],
    },
}

# Greetings handled separately (no RAG needed)
GREETING_PATTERNS = [
    r"^(hi|hello|hey|namaste|good morning|good afternoon|good evening)\b",
    r"^(how are you|what's up|whats up|yo)\b",
]

# Out-of-scope detection
OUT_OF_SCOPE_KEYWORDS = [
    "weather", "cricket", "movie", "song", "joke",
    "recipe", "game", "stock market", "bitcoin",
]

# Department extraction from question
DEPARTMENT_MAP = {
    "cse": ["cse", "computer science", "cs"],
    "iot_ai": ["iot", "artificial intelligence", "ai", "iot & ai", "iot and ai"],
    "ece": ["ece", "electronics", "communication"],
    "eee": ["eee", "electrical"],
    "mech": ["mechanical", "mech"],
    "civil": ["civil"],
    "it": ["information technology", " it "],
    "biotech": ["biotech", "biotechnology"],
    "mba": ["mba", "management"],
    "mca": ["mca"],
}


def classify_intent(question: str) -> Dict:
    """
    Classify a student question into an intent category.

    Returns:
        {
            "intent": str,          # e.g. "placement", "noc", "general"
            "department": str|None, # e.g. "cse", "iot_ai"
            "is_greeting": bool,
            "is_out_of_scope": bool,
        }
    """
    q_lower = question.lower().strip()

    # Check greetings first
    for pattern in GREETING_PATTERNS:
        if re.search(pattern, q_lower):
            return {
                "intent": "greeting",
                "department": None,
                "is_greeting": True,
                "is_out_of_scope": False,
            }

    # Check out-of-scope
    if any(kw in q_lower for kw in OUT_OF_SCOPE_KEYWORDS):
        return {
            "intent": "out_of_scope",
            "department": None,
            "is_greeting": False,
            "is_out_of_scope": True,
        }

    # Score each intent by keyword matches
    scores: Dict[str, int] = {}
    for intent, rules in INTENT_RULES.items():
        score = 0
        for kw in rules["keywords"]:
            if kw in q_lower:
                score += 1
        for pattern in rules.get("patterns", []):
            if re.search(pattern, q_lower):
                score += 2  # Regex matches get higher weight
        if score > 0:
            scores[intent] = score

    # Extract department
    department = None
    for dept, aliases in DEPARTMENT_MAP.items():
        if any(alias in q_lower for alias in aliases):
            department = dept
            break

    # Determine best intent
    if scores:
        best_intent = max(scores, key=scores.get)
    else:
        best_intent = "general"

    return {
        "intent": best_intent,
        "department": department,
        "is_greeting": False,
        "is_out_of_scope": False,
    }
