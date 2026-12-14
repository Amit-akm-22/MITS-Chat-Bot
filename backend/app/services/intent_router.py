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


# Non-person tokens that commonly appear in NbN / NOC / No-Dues / Bonafide queries
_NBN_NON_PERSON_WORDS = {
    # Pronouns / self-references / prepositions / articles
    "i", "me", "my", "mine", "myself", "we", "our", "ours", "you", "your", "yours",
    "he", "him", "his", "she", "her", "hers", "they", "them", "their", "theirs",
    "the", "a", "an", "this", "that", "these", "those", "it", "its",
    "of", "for", "from", "to", "in", "at", "on", "with", "by", "about", "as", "into",
    "mera", "meri", "mere", "mujhe", "apna", "apni", "apne", "hum", "humara", "humari",
    # Action / question / filler words
    "give", "get", "show", "tell", "check", "find", "fetch", "see", "view", "know",
    "want", "need", "please", "pls", "plz", "kindly", "share", "send", "provide",
    "what", "which", "where", "when", "why", "who", "whom", "whose", "how",
    "is", "are", "was", "were", "be", "been", "has", "have", "had", "do", "does", "did",
    "can", "could", "will", "would", "shall", "should", "may", "might", "if",
    "explain", "describe", "list", "help", "regarding", "related", "between", "and", "or",
    "many", "much", "long", "until", "till", "still", "already", "yet", "now", "today", "soon",
    "any", "some", "all", "both", "new", "old", "last", "first", "next", "only", "also",
    "batao", "bataiye", "bataye", "dikhao", "chahiye", "hua", "hui", "hoga", "hogi",
    "hai", "hain", "tha", "thi", "the", "kya", "kab", "kaha", "kahan", "tak", "kitne",
    "kitna", "ka", "ki", "ke", "ko", "se", "mein", "par", "pe", "bhai", "yaar", "sir", "mam",
    # Honorifics (stripped when normalizing names)
    "mr", "mrs", "ms", "miss", "dr", "prof", "shri", "smt", "er",
    # NbN / document / status / processing terms
    "noc", "no", "dues", "nodues", "bonafide", "bona", "fide", "nbn", "portal", "one", "desk",
    "application", "applications", "app", "apps", "certificate", "certificates", "cert",
    "clearance", "clearances", "status", "stage", "stages", "history", "progress",
    "record", "records", "details", "detail", "info", "information", "report", "summary",
    "approval", "approvals", "approved", "approve", "pending", "rejected", "reject",
    "issued", "issue", "ready", "verified", "verification", "verify", "processing", "processed",
    "working", "handling", "reviewing", "checking", "getting", "applying", "issuing",
    "generating", "downloading", "uploading", "submitting", "completing", "clearing",
    "updated", "updating", "current", "latest", "active", "recent", "earlier", "previous",
    "own", "self", "overall", "complete", "full", "exact", "detailed", "fast", "quickly",
    "days", "day", "remaining", "left", "deadline", "date", "time", "duration", "period",
    "procedure", "process", "rules", "rule", "guidelines", "guideline", "steps", "step",
    "documents", "document", "required", "require", "form", "forms", "apply", "submit", "submitted",
    "objection", "validity", "valid", "format", "letter", "copy", "online", "offline",
    # Purposes & college terms
    "internship", "internships", "training", "summer", "winter", "industrial", "job",
    "placement", "placements", "company", "organization", "firm",
    "passport", "visa", "loan", "education", "educational", "scholarship", "bank",
    "hostel", "library", "exam", "exams", "examination", "degree", "marksheet", "tc",
    "department", "dept", "hod", "tnp", "t&p", "office", "accounts", "account",
    "coordinator", "general", "registrar", "college", "institute", "university",
    "mits", "gwalior", "student", "students", "candidate", "applicant", "user", "id",
}

_THIRD_PARTY_RELATION_RE = re.compile(
    r"\b(?:my\s+friend|a\s+friend|friend(?:'s)?|dost|classmate|roommate|batchmate|"
    r"brother|sister|cousin|someone\s+else(?:'s)?|another\s+student(?:'s)?|"
    r"other\s+student(?:'s)?|other\s+person(?:'s)?|kisi\s+aur)\b",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_ROLL_NUMBER_RE = re.compile(r"\b(\d{4}[a-z]{2,5}\d{2,6}|\d{2}[a-z]{2,5}\d{1,4}[a-z]{0,4}\d{1,4})\b", re.IGNORECASE)
_NBN_KEYWORD_BOUNDARY_RE = re.compile(
    r"\b(?:noc|no[- ]?dues|nodues|bonafide|bona[- ]?fide|application|applications|certificate)\b",
    re.IGNORECASE,
)


_LEADING_NAME_STRIP_WORDS = {
    "the", "a", "an", "student", "candidate", "applicant",
    "mr", "mrs", "ms", "miss", "dr", "prof", "shri", "smt", "er",
}


def _clean_person_name_tokens(raw_phrase: str) -> Optional[List[str]]:
    """
    Extract clean name tokens from a candidate phrase.
    Strips only articles/titles (never 'my', 'internship', etc.) before collecting
    contiguous alphabetic non-stopword tokens.
    Returns 1..4 lowercase tokens, or None if not a valid person name.
    """
    cleaned = re.sub(r"['’]s\b", "", raw_phrase.lower())
    words = re.findall(r"[a-z]+", cleaned)
    if not words:
        return None

    # Strip only leading articles/honorifics (e.g. "the", "mr", "dr"), NOT "my" or "internship"
    while words and words[0] in _LEADING_NAME_STRIP_WORDS:
        words.pop(0)
    if not words:
        return None

    # Collect contiguous non-person-stopword tokens; stop if another non-person marker appears
    name_tokens: List[str] = []
    for w in words:
        if w in _NBN_NON_PERSON_WORDS:
            break
        name_tokens.append(w)

    if not (1 <= len(name_tokens) <= 4):
        return None
    if not all(len(t) >= 2 for t in name_tokens):
        return None
    if not any(len(t) >= 3 for t in name_tokens):
        return None
    return name_tokens


def extract_nbn_target_subject(question: str) -> Optional[Dict[str, str]]:
    """
    Detect if an NbN status query targets a specific person, roll number, email,
    or third-party relationship (e.g. "noc status of ayan ahmed khan", "my friend's no dues").

    Returns None when the query refers only to the user themselves ("my noc status")
    or contains no identifiable target subject.
    """
    if not question or not question.strip():
        return None

    q = question.strip()

    # 1. Explicit third-party reference ("my friend", "another student", "someone else")
    rel_match = _THIRD_PARTY_RELATION_RE.search(q)
    if rel_match:
        phrase = rel_match.group(0).strip()
        return {"kind": "third_party", "value": phrase.lower(), "raw": phrase}

    # 2. Explicit email address in query
    email_match = _EMAIL_RE.search(q)
    if email_match:
        email = email_match.group(0).strip()
        return {"kind": "email", "value": email.lower(), "raw": email}

    # 3. Explicit MITS roll / enrollment number (exclude NOC-XXX / ND-XXX application IDs)
    q_without_app_ids = re.sub(r"\b(?:noc|nd|bon)-[a-z0-9-]+\b", " ", q, flags=re.IGNORECASE)
    roll_match = _ROLL_NUMBER_RE.search(q_without_app_ids)
    if roll_match:
        roll = roll_match.group(1).strip()
        return {"kind": "roll_number", "value": roll.lower(), "raw": roll}

    # 4a. Preposition target: "... of <name>" or "... for <name>"
    # Skip "for" when immediately preceded by purpose nouns like "internship for ..."
    for m in re.finditer(
        r"(?<!internship\s)(?<!training\s)\b(?:of|for|about)\s+([A-Za-z][A-Za-z.\s'’-]{1,60})",
        q,
        re.IGNORECASE,
    ):
        tokens = _clean_person_name_tokens(m.group(1))
        if tokens:
            val = " ".join(tokens)
            return {"kind": "name", "value": val, "raw": val.title()}

    # 4b. Possessive / Hinglish "ka/ki/ke": "<name>'s noc" or "<name> ka no dues"
    for m in re.finditer(
        r"([A-Za-z][A-Za-z.\s]{1,50}?)\s*(?:['’]s|\bka\b|\bki\b|\bke\b)\s+"
        r"(?:the\s+)?(?:noc|no[- ]?dues|nodues|bonafide|bona[- ]?fide|status|application|certificate)",
        q,
        re.IGNORECASE,
    ):
        # Take tokens right before 's / ka / ki / ke by finding the trailing contiguous non-stopword slice
        raw_words = re.findall(r"[a-z]+", m.group(1).lower())
        trailing: List[str] = []
        for w in reversed(raw_words):
            if w in _NBN_NON_PERSON_WORDS:
                break
            trailing.insert(0, w)
        if 1 <= len(trailing) <= 4 and all(len(t) >= 2 for t in trailing) and any(len(t) >= 3 for t in trailing):
            val = " ".join(trailing)
            return {"kind": "name", "value": val, "raw": val.title()}

    # 4c. Name placed directly before NbN keyword without preposition: "ayan ahmed khan noc status"
    kw_match = _NBN_KEYWORD_BOUNDARY_RE.search(q)
    if kw_match:
        prefix = q[:kw_match.start()].strip()
        if prefix:
            raw_words = re.findall(r"[a-z]+", prefix.lower())
            trailing = []
            for w in reversed(raw_words):
                if w in _NBN_NON_PERSON_WORDS:
                    break
                trailing.insert(0, w)
            if 1 <= len(trailing) <= 4 and all(len(t) >= 2 for t in trailing) and any(len(t) >= 3 for t in trailing):
                val = " ".join(trailing)
                return {"kind": "name", "value": val, "raw": val.title()}

    return None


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

    # Detect if query explicitly asks about personal status OR targets a specific person's NbN status
    nbn_target = (
        extract_nbn_target_subject(question)
        if (has_no_dues or has_noc or has_bonafide or has_all_apps)
        else None
    )
    status_inquiry = bool(re.search(
        r"(?:kaha tak|approve hua|approve ho gaya|status|pending|remaining|left|kitne din|kab tak|ready|kya hua)",
        q_lower
    ))
    is_personal_inquiry = (
        is_personal
        or (nbn_target is not None)
        or (status_inquiry and (has_no_dues or has_noc or has_bonafide or has_all_apps))
    )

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
                "nbn_target": nbn_target,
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
                "nbn_target": nbn_target,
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
                "nbn_target": nbn_target,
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
                "nbn_target": nbn_target,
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
                "nbn_target": nbn_target,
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
