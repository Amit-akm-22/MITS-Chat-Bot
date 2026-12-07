"""
NLP Pre-processor — Query Normalization, Spell Correction, and Intent Extraction.

Handles:
1. Contraction expansion (what's -> what is, who's -> who is, can't -> cannot)
2. Domain-preserving spell correction (e.g. 'cources' -> 'courses', 'prncipal' -> 'principal')
   while protecting MITS-specific acronyms and names (MITS, RGPV, CSE, HOD, etc.)
3. Question type analysis (WHO, WHAT, HOW, WHERE, WHEN, WHY, CAN/IS)
4. Core entity/subject extraction
5. Retrieval query enrichment for hybrid search (BM25 + vector embeddings)
"""

import re
import logging
from typing import Dict, List, Tuple, Any, Optional

logger = logging.getLogger(__name__)

# Try importing pyspellchecker (fallback gracefully if not yet installed)
try:
    from spellchecker import SpellChecker
    _SPELL_AVAILABLE = True
except ImportError:
    _SPELL_AVAILABLE = False
    logger.warning("pyspellchecker not installed. Running in rule-based spell correction mode.")


# ── 1. Contraction Expansion Map ─────────────────────────────────────────────
CONTRACTIONS = {
    "what's": "what is",
    "whats": "what is",
    "who's": "who is",
    "whos": "who is",
    "how's": "how is",
    "hows": "how is",
    "where's": "where is",
    "wheres": "where is",
    "when's": "when is",
    "whens": "when is",
    "why's": "why is",
    "whys": "why is",
    "can't": "cannot",
    "cant": "cannot",
    "won't": "will not",
    "wont": "will not",
    "don't": "do not",
    "dont": "do not",
    "didn't": "did not",
    "didnt": "did not",
    "doesn't": "does not",
    "doesnt": "does not",
    "isn't": "is not",
    "isnt": "is not",
    "aren't": "are not",
    "arent": "are not",
    "i'm": "i am",
    "im": "i am",
    "i've": "i have",
    "ive": "i have",
    "it's": "it is",
    "its": "it is",
    "tell me": "tell me",
    "pls": "please",
    "plz": "please",
    "abt": "about",
    "info": "information",
    "fee struct": "fee structure",
    "fee structur": "fee structure",
}

# ── 2. Common Domain & Typo Dictionary ──────────────────────────────────────
# High-frequency college typos mapped directly for instant sub-millisecond correction
COMMON_COLLEGE_TYPOS = {
    # Question words
    "waht": "what",
    "wht": "what",
    "wat": "what",
    "whta": "what",
    "hwo": "how",
    "hw": "how",
    "ho": "how",
    "woh": "who",
    "wh": "who",
    "wehre": "where",
    "wher": "where",
    "wnen": "when",
    "whn": "when",
    "whch": "which",
    "wich": "which",

    # Academic & Courses
    "cource": "course",
    "cources": "courses",
    "corse": "course",
    "corses": "courses",
    "curse": "course",
    "curses": "courses",
    "syllubus": "syllabus",
    "sylabus": "syllabus",
    "syallabus": "syllabus",
    "syllbus": "syllabus",
    "curriculam": "curriculum",
    "curriculm": "curriculum",
    "semster": "semester",
    "semister": "semester",
    "sem": "semester",
    "depatment": "department",
    "departmnt": "department",
    "dept": "department",
    "branchs": "branches",
    "branc": "branch",
    "attendence": "attendance",
    "atendance": "attendance",
    "resut": "result",
    "reslt": "result",
    "resuts": "results",
    "cgpe": "cgpa",
    "sgpe": "sgpa",

    # Roles & Administration
    "prncipal": "principal",
    "princpal": "principal",
    "princple": "principal",
    "principel": "principal",
    "directer": "director",
    "directr": "director",
    "profeser": "professor",
    "profesor": "professor",
    "proffesor": "professor",
    "faculity": "faculty",
    "faculties": "faculty",
    "feculty": "faculty",
    "techer": "teacher",
    "techers": "teachers",
    "funder": "founder",
    "foundr": "founder",
    "chariman": "chairman",
    "cheirman": "chairman",

    # MITS NbN Portal Terms & Application Typos
    "nodues": "no dues",
    "no-dues": "no dues",
    "nodue": "no dues",
    "bonafied": "bonafide",
    "bonafy": "bonafide",
    "bonefide": "bonafide",
    "bonafieds": "bonafide",
    "clearence": "clearance",
    "clearnce": "clearance",
    "certifcate": "certificate",
    "certficate": "certificate",
    "cerficate": "certificate",
    "aplication": "application",
    "applicaion": "application",
    "aply": "apply",
    "aplied": "applied",
    "procces": "process",
    "procedur": "procedure",
    "prosedur": "procedure",

    # Admissions & Fees
    "admisson": "admission",
    "addmission": "admission",
    "addmissions": "admissions",
    "admision": "admission",
    "admisn": "admission",
    "eligiblity": "eligibility",
    "eligibilityy": "eligibility",
    "feer": "fee",
    "feees": "fees",
    "fes": "fees",
    "tution": "tuition",
    "tuton": "tuition",
    "hostl": "hostel",
    "hostle": "hostel",
    "messs": "mess",
    "scholorship": "scholarship",
    "scholership": "scholarship",
    "scolorship": "scholarship",
    "scolaship": "scholarship",
    "placment": "placement",
    "placments": "placements",
    "placemnt": "placement",
    "intrenship": "internship",
    "internshp": "internship",
    "internshps": "internships",

    # Facilities & Infrastructure
    "libary": "library",
    "librery": "library",
    "libry": "library",
    "labourity": "laboratory",
    "labourities": "laboratories",
    "laboratary": "laboratory",
    "cantin": "canteen",
    "cantene": "canteen",
    "campas": "campus",
    "campuss": "campus",
    "trnsport": "transport",
    "antiragging": "anti ragging",
    "anitragging": "anti ragging",

    # Misc
    "offfer": "offer",
    "offrs": "offers",
    "offred": "offered",
    "provid": "provide",
    "provids": "provides",
    "locatn": "location",
    "locaton": "location",
    "contct": "contact",
    "numbr": "number",
}

# ── 3. Domain Whitelist (Never corrupt these with spellcheck) ─────────────────
MITS_DOMAIN_WHITELIST = {
    # College Identity
    "mits", "gwalior", "madhav", "scindia", "rgpv", "aicte", "ugc", "naac", "nba", "nirf",
    # Branches & Degrees
    "btech", "mtech", "phd", "mca", "mba", "cse", "it", "ece", "eee", "me", "ce",
    "aids", "csbs", "mac", "iot", "ai", "csd", "cs",
    # Campus terms & systems
    "ims", "moodle", "tnp", "noc", "nbn", "hod", "dean", "proctor", "warden",
    "lpa", "ctc", "cgpa", "sgpa", "midsem", "endsem", "bonafide", "revaluation",
    # Notable Names & Leadership
    "praveen", "bansal", "manjaree", "pandit", "saxena", "shrivastava", "chaudhary",
    "kothari", "dwivedi", "tiwari", "sharma", "verma", "gupta", "mishra", "rathore",
    "sdc",
}

# Initialise SpellChecker with domain words loaded
_spell: Optional[Any] = None
if _SPELL_AVAILABLE:
    try:
        _spell = SpellChecker()
        # Add whitelisted domain words to spellchecker's vocabulary with high frequency
        _spell.word_frequency.load_words(list(MITS_DOMAIN_WHITELIST))
        _spell.word_frequency.load_words([
            "courses", "principal", "director", "hostel", "admission",
            "placement", "syllabus", "attendance", "scholarship", "library",
            "examination", "facilities", "engineering", "technology", "fees",
        ])
    except Exception as e:
        logger.warning(f"Failed to configure SpellChecker dictionary: {e}")
        _spell = None


# ── 4. NLP Functions ─────────────────────────────────────────────────────────

def expand_contractions(text: str) -> str:
    """Expand conversational contractions and informal abbreviations."""
    words = text.split()
    expanded = []
    for w in words:
        clean_w = w.lower().rstrip("?,.!;:")
        punct = w[len(clean_w):] if len(w) > len(clean_w) else ""
        if clean_w in CONTRACTIONS:
            expanded.append(CONTRACTIONS[clean_w] + punct)
        else:
            expanded.append(w)
    return " ".join(expanded)


def correct_spelling(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    """
    Correct misspelled words using domain dictionary + pyspellchecker.
    Preserves:
    - Proper nouns (words starting with uppercase WITHIN a sentence, not just first word)
    - Domain acronyms and department codes (CSD, CSE, etc.)
    - Titles (Dr., Prof., Shri., etc.)
    - Words in MITS domain whitelist

    Returns:
        (corrected_text, list_of_replacements)
    """
    # Titles that should NEVER be spell-corrected
    PROTECTED_TITLES = {"dr", "dr.", "prof", "prof.", "shri", "shri.", "mr", "mr.", "ms", "ms.",
                        "mrs", "mrs.", "er", "er.", "ar", "ar."}

    words = text.split()
    corrected_words = []
    corrections: List[Tuple[str, str]] = []
    total_words = len(words)

    for idx, token in enumerate(words):
        # Separate punctuation
        match = re.match(r"^([^\w]*)(\w[\w\.-]*)([^\w]*)$", token)
        if not match:
            corrected_words.append(token)
            continue

        prefix, word, suffix = match.groups()
        lower_word = word.lower().rstrip(".")

        # ── Never touch titles ──────────────────────────────────────────────
        if lower_word in PROTECTED_TITLES or word.endswith(".") and len(word) <= 5:
            corrected_words.append(token)
            continue

        # ── Never touch domain whitelist words ─────────────────────────────
        if lower_word in MITS_DOMAIN_WHITELIST or lower_word.upper() in MITS_DOMAIN_WHITELIST:
            corrected_words.append(token)
            continue

        # ── Never touch ALL-CAPS words (acronyms: CSD, CSE, HOD) ──────────
        if word.isupper() and len(word) >= 2:
            corrected_words.append(token)
            continue

        # ── Never touch proper nouns: Title-Case words that are NOT the first word ──
        # This protects names like "Mahesh", "Parmar", "Nishant", "Chauhan"
        if word.istitle() and idx > 0:
            corrected_words.append(token)
            continue

        # ── Check common college typos dictionary (fast exact lookup) ──────
        if lower_word in COMMON_COLLEGE_TYPOS:
            replacement = COMMON_COLLEGE_TYPOS[lower_word]
            if word.istitle():
                replacement = replacement.capitalize()
            corrected_words.append(f"{prefix}{replacement}{suffix}")
            corrections.append((word, replacement))
            continue

        # ── Use pyspellchecker if available ───────────────────────────────
        # Only correct lowercase words (all-lowercase = likely a typo, not a name)
        if _spell and not word.isdigit() and len(word) > 3 and word.islower():
            if lower_word in _spell:
                corrected_words.append(token)
            else:
                candidate = _spell.correction(lower_word)
                if candidate and candidate != lower_word:
                    # Only accept corrections that are close in length
                    if abs(len(candidate) - len(lower_word)) <= 2:
                        corrected_words.append(f"{prefix}{candidate}{suffix}")
                        corrections.append((word, candidate))
                        continue
                corrected_words.append(token)
        else:
            corrected_words.append(token)

    return " ".join(corrected_words), corrections


def parse_question_type(text: str) -> Dict[str, Any]:
    """
    Extract interrogative question intent (What, How, Who, Where, When, Why, Can/Is).
    Identifies the interrogative focus and core topic entity.
    """
    lower = text.lower().strip()

    q_type = "GENERAL"
    focus_topic = lower

    if re.search(r"\b(who|whos|who is|who are|who was|who were|who founded|who made|who built)\b", lower):
        q_type = "WHO"
        # Extract target person/role e.g. "who is the principal" -> "principal"
        focus_topic = re.sub(r"^(can you tell me\s+)?(who\s+(is|are|was|were|the|founded|made|built)\s+)+", "", lower).strip()

    elif re.search(r"\b(how|hows|how to|how can|how do|how does|how will)\b", lower):
        q_type = "HOW"
        # Extract target process e.g. "how to get noc for internship" -> "get noc for internship"
        focus_topic = re.sub(r"^(can you tell me\s+)?(how\s+(to|can i|can we|do i|do we|does one|will)\s+)+", "", lower).strip()

    elif re.search(r"\b(where|wheres|where is|where are|where can i find)\b", lower):
        q_type = "WHERE"
        focus_topic = re.sub(r"^(can you tell me\s+)?(where\s+(is|are|the|can i find)\s+)+", "", lower).strip()

    elif re.search(r"\b(when|whens|when is|when will|when does|when do|last date|deadline)\b", lower):
        q_type = "WHEN"
        focus_topic = re.sub(r"^(can you tell me\s+)?(when\s+(is|will|does|do|the)\s+)+", "", lower).strip()

    elif re.search(r"\b(what|whats|what is|what are|what was|which|which are)\b", lower):
        q_type = "WHAT"
        focus_topic = re.sub(r"^(can you tell me\s+)?(what\s+(is|are|was|the)\s+)+", "", lower).strip()

    elif re.search(r"\b(can i|is there|are there|do we have|does mits have)\b", lower):
        q_type = "VERIFY"
        focus_topic = re.sub(r"^(can i|is there|are there|do we have|does mits have)\s+", "", lower).strip()

    return {
        "question_type": q_type,
        "focus_topic": focus_topic,
    }


def enrich_for_retrieval(query: str, q_type: str, focus_topic: str) -> str:
    """
    Enrich the user query with targeted semantic keywords based on question type
    to maximize BM25 keyword matching and vector similarity.
    """
    enriched_parts = [query]
    lower = query.lower()

    # Interrogative expansion keywords
    if q_type == "WHO":
        if "principal" in lower:
            enriched_parts.append("MITS Gwalior Principal leadership head administration director")
        elif "director" in lower:
            enriched_parts.append("MITS Gwalior Director leadership head administration principal")
        elif "hod" in lower or "head" in lower:
            enriched_parts.append("MITS Gwalior Department Head HOD professor faculty")
        elif "dean" in lower:
            enriched_parts.append("MITS Gwalior Deans academic student welfare administration")
        elif "founder" in lower or "founded" in lower:
            enriched_parts.append("MITS Gwalior established history Madhav Rao Scindia founder 1957")
        else:
            enriched_parts.append("MITS Gwalior faculty administration professor staff")

    elif q_type == "HOW":
        enriched_parts.append("procedure steps process application guidelines MITS Gwalior")
        if "noc" in lower:
            enriched_parts.append("NOC internship training approval letter bonafide no objection certificate")
        elif "admission" in lower:
            enriched_parts.append("admission counseling JEE DTE MP cutoff registration")
        elif "fee" in lower:
            enriched_parts.append("fee payment portal challan online netbanking IMS")

    elif q_type == "WHAT":
        if "course" in lower or "program" in lower:
            enriched_parts.append("courses offered B.Tech M.Tech Ph.D curriculum branches MITS Gwalior")
        elif "fee" in lower or "fees" in lower:
            enriched_parts.append("fee structure tuition semester annual charges caution money")
        elif "syllabus" in lower:
            enriched_parts.append("syllabus scheme subjects curriculum semester credits")

    elif q_type == "WHERE":
        enriched_parts.append("campus location building block infrastructure premises MITS Gwalior")

    elif q_type == "WHEN":
        enriched_parts.append("schedule dates calendar timeline academic session examination MITS Gwalior")

    # Always ensure MITS context is anchored
    if "mits" not in lower and "gwalior" not in lower:
        enriched_parts.append("MITS Gwalior")

    # Contact-info keyword boost: when the query is about phone/email/contact
    # of a person, append retrieval terms to surface contact-directory chunks
    _CONTACT_KEYWORDS = {"phone", "mobile", "contact", "email", "number", "call"}
    if any(ck in lower.split() for ck in _CONTACT_KEYWORDS):
        enriched_parts.append("phone mobile email contact number faculty profile")

    return " ".join(enriched_parts)


def preprocess_query(text: str) -> Dict[str, Any]:
    """
    Master Pre-NLP entry point:
    1. Expands contractions & informal text
    2. Performs typo and spelling correction
    3. Detects interrogative question type & focus subject
    4. Produces enriched search query for retrieval
    """
    if not text or not text.strip():
        return {
            "original_query": text,
            "clean_query": text,
            "retrieval_query": text,
            "question_type": "GENERAL",
            "focus_topic": "",
            "corrections": [],
        }

    # ── Pre-correction: protect person names from spell corruption ─────────
    # Case 1: "who is atul chauhan" / "how is X" → protect name after interrogative
    _person_name_match = re.match(
        r'^((?:who|how|what)\s+(?:is|was|are)\s+(?:the\s+)?)([A-Za-z][a-z]+(?:\s+[A-Za-z][a-z]+){0,2})\s*\??$',
        text.strip(), re.IGNORECASE
    )

    # Case 1b: Contact queries involving person names → protect the name
    # Covers: "phone number of X", "what is the phone number of X", "contact details of X",
    #         "email of X", "X phone number", "X contact", "dr. manish dixit phone number", etc.
    _CONTACT_PREFIX_RE = re.compile(
        r'^(?:(?:what\s+(?:is|are)|tell\s+me|give\s+me|can\s+you\s+(?:tell|give|share)\s+me|find|get|show)\s+(?:the\s+)?)?'
        r'(?:phone|contact|mobile|email|number|call|cell)'
        r'(?:\s+(?:number|no\.?|info|information|details|address|id))*'
        r'(?:\s+of|\s+for|\s+)?\s*'
        r'(?:of\s+|for\s+)?'
        r'((?:(?:dr|prof|mr|mrs|ms|shri)\.?\s+)?[A-Za-z][a-z]+(?:\s+[A-Za-z][a-z]+){0,2})\s*\??$',
        re.IGNORECASE
    )

    _NAME_FIRST_CONTACT_RE = re.compile(
        r'^((?:(?:dr|prof|mr|mrs|ms|shri)\.?\s+)?[A-Za-z][a-z]+(?:\s+(?!(?:phone|contact|mobile|email|call|cell|number|no|info|details)\b)[A-Za-z][a-z]+){0,2})\s+'
        r'(?:(?:phone|contact|mobile|email|call|cell|number)(?:\s+(?:number|no\.?|info|information|details|address|id))?)\s*\??$',
        re.IGNORECASE
    )

    _contact_prefix_match = None
    _name_first_contact_match = None
    if not _person_name_match:
        _contact_prefix_match = _CONTACT_PREFIX_RE.match(text.strip())
        if not _contact_prefix_match:
            _name_first_contact_match = _NAME_FIRST_CONTACT_RE.match(text.strip())

    # Case 2: Bare name query — 1-3 lowercase words, no question/topic words
    # e.g. "mahesh parmar", "nishant jain"
    _BARE_NAME_TOPIC_SKIP = {
        "mits", "gwalior", "department", "dept", "course", "fee", "hostel",
        "placement", "admission", "scholarship", "campus", "head", "hod",
        "lab", "library", "exam", "syllabus", "club", "sports", "bus",
        "faculty", "faculties", "student", "college", "university",
        "what", "who", "how", "where", "when", "why", "which", "tell",
        "explain", "describe", "list", "show", "give", "can", "does", "is", "are", "do",
    }
    _bare_words = text.strip().lower().split()
    _is_bare_name = (
        not _person_name_match
        and not _contact_prefix_match
        and not _name_first_contact_match
        and 1 <= len(_bare_words) <= 3
        and not any(w in _BARE_NAME_TOPIC_SKIP for w in _bare_words)
        and all(w.isalpha() for w in _bare_words)
    )

    # Step 1: Contractions
    expanded = expand_contractions(text.strip())

    # Step 2: Spelling Correction
    if _person_name_match:
        # Protect the name part — only spell-correct the prefix ("who is")
        prefix_part = _person_name_match.group(1)
        name_part = _person_name_match.group(2)
        corrected_prefix, corrections = correct_spelling(prefix_part)
        corrected = corrected_prefix.rstrip() + " " + name_part
    elif _contact_prefix_match:
        # Protect the name part in "phone number of NAME" style queries
        name_part = _contact_prefix_match.group(1)
        prefix_part = text.strip()[:text.strip().lower().find(name_part.lower())]
        corrected_prefix, corrections = correct_spelling(prefix_part)
        corrected = corrected_prefix.rstrip() + " " + name_part
    elif _name_first_contact_match:
        # Protect the name part in "NAME phone number" style queries
        name_part = _name_first_contact_match.group(1)
        suffix_part = text.strip()[text.strip().lower().find(name_part.lower()) + len(name_part):]
        corrected_suffix, corrections = correct_spelling(suffix_part)
        corrected = name_part + " " + corrected_suffix.lstrip()
    elif _is_bare_name:
        # Short bare-name query — skip spell correction entirely to preserve names
        corrected = expanded
        corrections = []
    else:
        corrected, corrections = correct_spelling(expanded)

    # Step 3: Question Type & Focus Topic
    q_info = parse_question_type(corrected)
    q_type = q_info["question_type"]
    focus = q_info["focus_topic"]

    # Step 4: Retrieval Query Enrichment
    retrieval_query = enrich_for_retrieval(corrected, q_type, focus)

    if corrections:
        logger.info(f"Pre-NLP spell corrections: {corrections} | '{text}' → '{corrected}'")

    return {
        "original_query": text,
        "clean_query": corrected,
        "retrieval_query": retrieval_query,
        "question_type": q_type,
        "focus_topic": focus,
        "corrections": corrections,
    }
