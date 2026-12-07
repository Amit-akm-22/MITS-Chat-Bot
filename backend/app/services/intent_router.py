"""
Intent Router — Enhanced for MITS College Information + MITS NbN Portal Tool Calling.

Categories supported:
1. COLLEGE_INFORMATION  → RAG pipeline (admissions, courses, fees, placements, faculty, rules)
2. NO_DUES_STATUS       → Live NbN API (get_no_dues_status)
3. NOC_STATUS           → Live NbN API (get_noc_status)
4. BONAFIDE_STATUS      → Live NbN API (get_bonafide_status)
5. APPLICATION_HISTORY  → Live NbN API (get_application_history)
6. MIXED_QUERY          → Hybrid (RAG for college process + NbN API for live application status)

Supports English and Hinglish phrasings, spelling variants, and conversational follow-ups.
"""

import re
import logging
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

# ── Personal Status Markers (English & Hinglish) ─────────────
PERSONAL_MARKERS = [
    # English
    r"\bmy\b", r"\bmine\b", r"\bi\b", r"\bme\b",
    r"\bmy status\b", r"\bcheck my\b", r"\bis my\b", r"\bhas my\b",
    r"\bwhen will my\b", r"\bwhere is my\b", r"\bhow many days.*(?:remaining|left)\b",
    r"\bwhich department.*(?:processing|pending)\b", r"\bprogress of my\b",
    r"\bam i cleared\b", r"\bmy clearance\b", r"\bmy application\b",
    
    # Hinglish
    r"\bmera\b", r"\bmeri\b", r"\bmere\b", r"\bmujhe\b",
    r"\bkaha tak pahuncha\b", r"\bkahan tak pahuncha\b",
    r"\bkya hua\b", r"\bapprove hua\b", r"\bpass hua\b",
    r"\bkitne din bache\b", r"\bkitne din baaki\b",
    r"\bkaha atka\b", r"\bkaha pending hai\b", r"\bkab milega\b",
    r"\bkab tak milega\b", r"\bkab approve hoga\b",
]

# Informational / Process Markers (for MIXED_QUERY detection)
PROCESS_MARKERS = [
    r"\bexplain\b", r"\bprocess\b", r"\bprocedure\b", r"\bhow to apply\b",
    r"\brules\b", r"\bguidelines\b", r"\bdocuments required\b",
    r"\bkaise apply kare\b", r"\bkaise banta hai\b", r"\bkaise banaye\b",
    r"\bhow do i apply\b", r"\bhow can i apply\b",
]

# ── General College Intent Rules ─────────────────────────────
COLLEGE_RULES: Dict[str, Dict] = {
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
            "application form", "fee structure", "fees", "fee", "tuition",
            "tuition fee", "merit list",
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
        "patterns": [r"\bhostel\b"],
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
            "founder", "founded", "scindia", "leadership", "administration",
            "registrar", "proctor", "chancellor",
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

GREETING_PATTERNS = [
    r"^(hi|hello|hey|namaste|good morning|good afternoon|good evening)\b",
    r"^(how are you|what's up|whats up|yo)\b",
]

OUT_OF_SCOPE_KEYWORDS = [
    "weather", "cricket", "movie", "song", "joke",
    "recipe", "game", "stock market", "bitcoin",
]

DEPARTMENT_MAP = {
    "cse": ["cse", "computer science", "cs"],
    "csd": ["csd", "computer science and design", "cs design", "c.s.d"],
    "iot_ai": ["iot", "artificial intelligence", "ai", "iot & ai", "iot and ai"],
    "ece": ["ece", "electronics", "communication"],
    "eee": ["eee", "electrical"],
    "mech": ["mechanical", "mech"],
    "civil": ["civil"],
    "it": ["information technology", " it "],
    "biotech": ["biotech", "biotechnology"],
    "mba": ["mba", "management"],
    "mca": ["mca"],
    "mac": ["mac", "mathematics and computing", "math computing"],
    "physics": ["physics", "applied physics"],
    "chemistry": ["chemistry", "applied chemistry"],
}


def _matches_any(patterns: List[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def classify_intent(question: str) -> Dict[str, Any]:
    """
    Classify student query into one of:
    - COLLEGE_INFORMATION
    - NO_DUES_STATUS
    - NOC_STATUS
    - BONAFIDE_STATUS
    - APPLICATION_HISTORY
    - MIXED_QUERY
    - greeting / out_of_scope
    """
    q_lower = question.lower().strip()

    # 1. Greetings
    for pattern in GREETING_PATTERNS:
        if re.search(pattern, q_lower):
            return {
                "intent": "greeting",
                "category": "greeting",
                "department": None,
                "is_greeting": True,
                "is_out_of_scope": False,
                "is_personal_nbn": False,
                "is_mixed": False,
                "nbn_tool": None,
            }

    # 2. Out of scope
    if any(kw in q_lower for kw in OUT_OF_SCOPE_KEYWORDS):
        return {
            "intent": "out_of_scope",
            "category": "out_of_scope",
            "department": None,
            "is_greeting": False,
            "is_out_of_scope": True,
            "is_personal_nbn": False,
            "is_mixed": False,
            "nbn_tool": None,
        }

    # Extract department if mentioned
    department = None
    for dept, aliases in DEPARTMENT_MAP.items():
        if any(re.search(r'\b' + re.escape(alias.strip()) + r'\b', q_lower) for alias in aliases):
            department = dept
            break

    # 3. Check for personal NbN application intents
    is_personal = _matches_any(PERSONAL_MARKERS, q_lower)
    has_process_request = _matches_any(PROCESS_MARKERS, q_lower)

    # Specific topic detection for NbN services
    has_no_dues = bool(re.search(r"\bno[- ]?dues\b|\bnodues\b", q_lower))
    has_noc = bool(re.search(r"\bnoc\b|\bno objection\b", q_lower))
    has_bonafide = bool(re.search(r"\bbonafide\b|\bbona fide\b", q_lower))
    has_all_apps = bool(re.search(r"\bapplications\b|\bapplication status\b|\ball applications\b|\bkya kya apply\b", q_lower))

    # Detect if query explicitly asks about personal status even without explicit "my"
    # e.g., "is my certificate ready?", "no dues approve hua kya?", "how many days remaining for no dues?"
    status_inquiry = bool(re.search(
        r"(?:kaha tak|approve hua|approve ho gaya|status|pending|remaining|left|kitne din|kab tak|ready|kya hua)",
        q_lower
    ))
    is_personal_inquiry = is_personal or (status_inquiry and (has_no_dues or has_noc or has_bonafide or has_all_apps))

    if is_personal_inquiry:
        # Check for MIXED_QUERY: Wants both college procedural explanation AND personal status
        if has_process_request:
            tool = None
            if has_no_dues:
                tool = "get_no_dues_status"
            elif has_noc:
                tool = "get_noc_status"
            elif has_bonafide:
                tool = "get_bonafide_status"
            else:
                tool = "get_application_history"

            return {
                "intent": "MIXED_QUERY",
                "category": "mixed",
                "department": department,
                "is_greeting": False,
                "is_out_of_scope": False,
                "is_personal_nbn": True,
                "is_mixed": True,
                "nbn_tool": tool,
            }

        # Individual NbN live status categories
        if has_no_dues:
            return {
                "intent": "NO_DUES_STATUS",
                "category": "no_dues",
                "department": department,
                "is_greeting": False,
                "is_out_of_scope": False,
                "is_personal_nbn": True,
                "is_mixed": False,
                "nbn_tool": "get_no_dues_status",
            }
        elif has_noc:
            return {
                "intent": "NOC_STATUS",
                "category": "noc",
                "department": department,
                "is_greeting": False,
                "is_out_of_scope": False,
                "is_personal_nbn": True,
                "is_mixed": False,
                "nbn_tool": "get_noc_status",
            }
        elif has_bonafide:
            return {
                "intent": "BONAFIDE_STATUS",
                "category": "bonafide",
                "department": department,
                "is_greeting": False,
                "is_out_of_scope": False,
                "is_personal_nbn": True,
                "is_mixed": False,
                "nbn_tool": "get_bonafide_status",
            }
        elif has_all_apps or "application" in q_lower or "certificate" in q_lower:
            return {
                "intent": "APPLICATION_HISTORY",
                "category": "applications",
                "department": department,
                "is_greeting": False,
                "is_out_of_scope": False,
                "is_personal_nbn": True,
                "is_mixed": False,
                "nbn_tool": "get_application_history",
            }

    # 4. Standard College Information Intent (RAG)
    # Check if general query relates to NOC/No-Dues/Bonafide process without personal request
    if has_no_dues or has_noc or has_bonafide or "nbn" in q_lower:
        return {
            "intent": "COLLEGE_INFORMATION",
            "category": "noc",
            "department": department,
            "is_greeting": False,
            "is_out_of_scope": False,
            "is_personal_nbn": False,
            "is_mixed": False,
            "nbn_tool": None,
        }

    # Score college category rules
    scores: Dict[str, int] = {}
    for cat, rules in COLLEGE_RULES.items():
        score = 0
        for kw in rules["keywords"]:
            if kw in q_lower:
                score += 1
        for pattern in rules.get("patterns", []):
            if re.search(pattern, q_lower):
                score += 2
        if score > 0:
            scores[cat] = score

    best_category = max(scores, key=scores.get) if scores else "general"

    return {
        "intent": "COLLEGE_INFORMATION",
        "category": best_category,
        "department": department,
        "is_greeting": False,
        "is_out_of_scope": False,
        "is_personal_nbn": False,
        "is_mixed": False,
        "nbn_tool": None,
    }
