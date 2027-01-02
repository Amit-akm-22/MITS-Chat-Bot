"""
Chat API endpoint — the primary user-facing endpoint.
Routes questions through the LangGraph pipeline with structured responses.
"""

import json
import uuid
import logging
from typing import Any, Optional
from fastapi import APIRouter, Depends, Request, Response, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
import httpx

from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    ChatMessageItem,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummaryItem,
    ConversationUpdate,
    FeedbackRequest,
    FeedbackResponse,
    GoogleVerifyRequest,
    UserMemoryItem,
    UserMemoryListResponse,
)
from app.models.database import (
    ChatHistory,
    ChatFeedback,
    ChatMessage,
    Conversation,
    UserMemory,
    async_session,
    get_db,
)
from app.services.rag_pipeline import process_chat
from app.services.fallback_store import fallback_store, is_db_connection_error
from app.services.graph import get_graph_checkpointer, stream_chat_pipeline
from app.services.memory import (
    ConversationAccessError,
    ConversationNotFoundError,
    delete_conversation,
    delete_user_memory,
    get_conversation_detail,
    list_conversations,
    list_user_memories,
    rename_conversation,
    resolve_or_create_conversation,
)
from app.services.observability import trace_feedback, trace_stream
from app.core.rate_limiter import rate_limit_middleware
from app.core.content_filter import check_input_safety
from app.core.security import (
    GUEST_COOKIE_NAME,
    create_access_token,
    create_guest_identity,
    get_actor_identity_from_request,
    get_student_identity_from_request,
)
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(prefix="/api/chat", tags=["Chat"])


# ── Fast-path for Generic Greetings ───────────────────────
GENERIC_RESPONSES = {
    # Greetings
    "hello": "Hello! I am the MITS AI Copilot. How can I help you with Madhav Institute of Technology & Science today?",
    "hi": "Hi there! I'm the MITS AI Copilot. How can I assist you?",
    "hey": "Hey! I am the MITS AI Copilot. What would you like to know about MITS?",
    "greetings": "Greetings! I'm the MITS AI Copilot. How may I assist you today?",
    "hiya": "Hiya! How can I help you with MITS?",
    "yo": "Hello! I am the MITS AI Copilot. How can I help you today?",
    "sup": "Hello! I'm here to help you with anything related to MITS Gwalior.",
    "whats up": "Hello! I'm here to help you with anything related to MITS Gwalior.",
    "whatsup": "Hello! I'm here to help you with anything related to MITS Gwalior.",
    "howdy": "Howdy! How can I assist you with MITS today?",
    "good morning": "Good morning! How can I help you with MITS today?",
    "good evening": "Good evening! How can I help you with MITS today?",
    "good afternoon": "Good afternoon! How can I help you with MITS today?",
    "morning": "Good morning! How can I assist you?",
    "evening": "Good evening! How can I assist you?",
    "afternoon": "Good afternoon! How can I assist you?",

    # Small Talk & Status
    "how are you": "I'm functioning perfectly, thank you! I am the MITS AI Copilot. How can I assist you today?",
    "how are you doing": "I'm doing great! Ready to help you with any MITS-related questions.",
    "hows it going": "Everything is running smoothly! How can I help you today?",
    "how is it going": "Everything is running smoothly! How can I help you today?",
    "what are you doing": "I'm currently waiting to assist you with any questions about Madhav Institute of Technology & Science!",
    "im good": "Glad to hear that! How can I assist you today?",
    "i am good": "Glad to hear that! How can I assist you today?",
    "fine": "That's good! How can I help you today?",
    "im fine": "That's great! Let me know if you need any information about MITS.",

    # Identity & Capabilities
    "who are you": "I am the MITS AI Copilot, a virtual assistant designed to help you with information about Madhav Institute of Technology & Science (MITS Gwalior).",
    "what are you": "I am the MITS AI Copilot, an AI-powered assistant built to provide information about MITS Gwalior.",
    "what is your name": "My name is MITS AI Copilot. I'm here to help you navigate MITS Gwalior!",
    "who made you": "I was developed to assist students, faculty, and visitors of Madhav Institute of Technology & Science (MITS Gwalior).",
    "what do you do": "I answer questions about MITS Gwalior, including academics, admissions, campus life, and administration. Just ask!",
    "help": "I'm here to help! You can ask me about MITS admissions, syllabus, faculty, fee structures, or campus facilities.",
    "can you help me": "Of course! You can ask me about MITS admissions, syllabus, faculty, fee structures, or campus facilities.",
    "what can you do": "I can provide information about MITS Gwalior—just ask me about admissions, academics, placements, or campus life!",
    "are you an ai": "Yes, I am an AI-powered assistant designed specifically for Madhav Institute of Technology & Science.",
    "are you a robot": "I am an AI, a virtual assistant here to help you with MITS-related information.",
    "are you a bot": "Yes, I'm the MITS AI Copilot bot! How can I help you today?",

    # Gratitude & Affirmations
    "thanks": "You're welcome! Let me know if you have any other questions about MITS.",
    "thank you": "You're very welcome! Is there anything else I can help you with?",
    "thanks a lot": "You're very welcome! Let me know if you need anything else.",
    "thank you so much": "You're most welcome! I'm always here to help.",
    "thx": "You're welcome!",
    "ty": "You're welcome!",
    "appreciate it": "Happy to help! Let me know if you need more info.",
    "i appreciate it": "You're welcome! Feel free to ask if you have more questions.",
    "cool": "Awesome! Let me know if you need anything else.",
    "awesome": "Great! Let me know if you have any other questions.",
    "great": "Wonderful! Let me know if you need anything else.",
    "nice": "Glad you think so! How else can I help?",
    "good": "Great! Let me know if you need any more help.",
    "perfect": "Excellent! Is there anything else you need?",
    "sounds good": "Great! Feel free to ask if you need more information.",
    "wow": "I'm glad I could impress! How else can I help?",
    "amazing": "Thank you! Let me know if you need anything else.",
    
    # Acknowledgments
    "ok": "Alright! Let me know if you need anything else.",
    "okay": "Alright! Let me know if you need anything else.",
    "alright": "Okay! Feel free to ask if you need anything.",
    "sure": "Alright! Let me know how else I can help.",
    "got it": "Great! If you have any more questions, just ask.",
    "understood": "Perfect. Let me know if you need more assistance.",
    "yes": "Okay! How can I assist you further?",
    "yeah": "Alright! How can I help?",
    "yep": "Got it! Need anything else?",
    "no": "Okay! Feel free to ask later if you need anything.",
    "nope": "Alright! Have a great day.",
    "nah": "Okay! Let me know if you change your mind.",

    # Sign-offs
    "bye": "Goodbye! Have a great day.",
    "goodbye": "Goodbye! Feel free to reach out anytime.",
    "see you": "See you later! Have a wonderful day.",
    "see ya": "See ya! Take care.",
    "talk to you later": "Talk to you later! I'll be here if you need me.",
    "ttyl": "Talk to you later!",
    "take care": "Take care! Have a great day.",
    "good night": "Good night! I'll be here if you need anything tomorrow.",
    "night": "Good night!",
    "cya": "See ya!",
    "quit": "Goodbye! Feel free to close the chat.",
    "exit": "Goodbye! Have a great day.",
}

def _levenshtein(a: str, b: str) -> int:
    """Simple Levenshtein distance for typo-tolerant greeting matching."""
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (ca != cb)))
        prev = curr
    return prev[-1]


def get_generic_response(query: str) -> str:
    """Return a canned greeting response, or None if this is a real question.
    
    Uses fuzzy matching to handle:
    - Typos: 'hllo' → 'hello', 'hlo' → 'hello'
    - Abbreviations: 'ty' → 'thank you'
    - Punctuation variants: 'hi!' → 'hi'
    """
    import re
    q = re.sub(r'[^\w\s]', '', query.lower()).strip()

    # Exact match first (fast path)
    if q in GENERIC_RESPONSES:
        return GENERIC_RESPONSES[q]

    # Fuzzy match — only for short inputs (1-3 words) to avoid false positives on real questions
    words = q.split()
    if len(words) <= 3:
        best_match = None
        best_dist = 999
        for key in GENERIC_RESPONSES:
            key_words = key.split()
            # Only compare if word count is similar
            if abs(len(key_words) - len(words)) <= 1:
                dist = _levenshtein(q, key)
                max_len = max(len(q), len(key))
                # Allow 1 edit per 4 chars (e.g. 'hllo' → 'hello' = 1 edit in 4 chars ✓)
                if dist <= max(1, max_len // 4) and dist < best_dist:
                    best_dist = dist
                    best_match = key
        if best_match:
            return GENERIC_RESPONSES[best_match]

    return None


# Expand vague 1-3 word MITS queries into better retrieval queries
MITS_QUERY_EXPANSIONS = {
    "mits":             "Madhav Institute of Technology and Science MITS Gwalior overview history establishment",
    "about mits":       "Madhav Institute of Technology and Science MITS Gwalior overview establishment history ranking",
    "mits gwalior":     "Madhav Institute of Technology and Science MITS Gwalior overview history ranking",
    "history":          "MITS Gwalior history establishment year founded milestones",
    "mits history":     "MITS Gwalior history founded year establishment milestones accreditation",
    "library":          "MITS Gwalior central library books digital resources facilities",
    "hostel":           "MITS Gwalior hostel accommodation boys girls warden facilities fee",
    "campus":           "MITS Gwalior campus facilities infrastructure area",
    "placement":        "MITS Gwalior placement statistics package companies visiting campus",
    "fee":              "MITS Gwalior tuition fee structure semester annual charges",
    "fees":             "MITS Gwalior tuition fee structure semester annual charges",
    "admission":        "MITS Gwalior admission process eligibility JEE cutoff procedure",
    "courses":          "MITS Gwalior courses offered BTech MTech PhD programs branches",
    "departments":      "MITS Gwalior departments branches CSE ECE ME CE IoT AI",
    "faculty":          "MITS Gwalior faculty professors teaching staff departments",
    "faculties":        "MITS Gwalior faculty professors teaching staff all members departments",
    "student life":     "MITS Gwalior student life clubs activities sports cultural events",
    "student life at mits": "MITS Gwalior student life extracurricular clubs sports cultural activities",
    "sports":           "MITS Gwalior sports facilities ground activities students",
    "clubs":            "MITS Gwalior student clubs technical cultural activities societies",
    "scholarship":      "MITS Gwalior scholarships financial aid merit SC ST OBC students",
    "exam":             "MITS Gwalior examination schedule pattern marks grading",
    "syllabus":         "MITS Gwalior syllabus curriculum subjects semester",
    "moodle":           "MITS Gwalior Moodle LMS online learning portal courses registration",
    "naac":             "MITS Gwalior NAAC accreditation grade ranking",
    "nba":              "MITS Gwalior NBA accreditation departments",
    "nirf":             "MITS Gwalior NIRF ranking national institutional",
    "internship":       "MITS Gwalior internship opportunities companies students training",
    "research":         "MITS Gwalior research publications projects faculty students",
    "anti ragging":     "MITS Gwalior anti ragging committee policy measures",
    "transport":        "MITS Gwalior transport bus facility routes students",
    "canteen":          "MITS Gwalior canteen food mess facility",
    "wifi":             "MITS Gwalior wifi internet connectivity campus",
    "infrastructure":   "MITS Gwalior infrastructure buildings labs classrooms facilities",
    "laboratory":       "MITS Gwalior laboratories labs equipment facilities departments",
    "labs":             "MITS Gwalior laboratories equipment practical facilities",
    # Department-specific expansions
    "csd":              "MITS Gwalior CSD Computer Science and Design department faculty courses",
    "csd department":   "MITS Gwalior Computer Science and Design CSD department faculty HOD courses",
    "cs design":        "MITS Gwalior Computer Science and Design CSD department",
    "mac":              "MITS Gwalior MAC Mathematics and Computing department faculty courses",
    "biotech":          "MITS Gwalior Biotechnology department faculty courses research",
    "moodle ims":       "MITS Gwalior IMS Moodle portal contact Atul Chauhan support",
}

# Common department name mappings for "faculty of X department" queries
_DEPT_FACULTY_EXPANSIONS = {
    "csd":  "Computer Science and Design CSD department faculty professors teaching staff MITS Gwalior",
    "cse":  "Computer Science Engineering CSE department faculty professors staff MITS Gwalior",
    "ece":  "Electronics Communication Engineering ECE department faculty professors MITS Gwalior",
    "eee":  "Electrical Engineering EEE department faculty professors staff MITS Gwalior",
    "me":   "Mechanical Engineering ME department faculty professors staff MITS Gwalior",
    "ce":   "Civil Engineering CE department faculty professors staff MITS Gwalior",
    "it":   "Information Technology IT department faculty professors staff MITS Gwalior",
    "mac":  "Mathematics and Computing MAC department faculty professors staff MITS Gwalior",
    "mba":  "MBA Management department faculty professors staff MITS Gwalior",
    "mca":  "MCA Computer Applications department faculty professors staff MITS Gwalior",
    "biotech": "Biotechnology department faculty professors staff MITS Gwalior",
    "iot":  "IoT AI Internet of Things department faculty professors staff MITS Gwalior",
    "physics": "Physics department faculty professors staff MITS Gwalior",
    "chemistry": "Chemistry department faculty professors staff MITS Gwalior",
}

# Titles that indicate a person-name query
_PERSON_TITLE_PREFIXES = ("dr.", "dr ", "prof.", "prof ", "shri.", "shri ", "mr.", "mr ", "ms.", "ms ", "mrs.", "mrs ")


def expand_vague_query(question: str) -> str:
    """Expand a short/vague query into a richer retrieval query using MITS context."""
    import re
    q = question.lower().strip()

    # ── 1. Detect person-name queries & contact-of-person queries ────────
    # e.g. "Dr. Mahesh Parmar", "Atul Chauhan", "who is Dr. Bansal", "who is atul chauhan"
    # and "phone number of manish dixit", "email of atul chauhan", "manish dixit contact"
    _contact_prefix_match = re.match(
        r'^(?:(?:what\s+(?:is|are)|tell\s+me|give\s+me|can\s+you\s+(?:tell|give|share)\s+me|find|get|show)\s+(?:the\s+)?)?'
        r'(?:phone|contact|mobile|email|number|call|cell)'
        r'(?:\s+(?:number|no\.?|info|information|details|address|id))*'
        r'(?:\s+of|\s+for|\s+)?\s*'
        r'(?:of\s+|for\s+)?'
        r'((?:(?:dr|prof|mr|mrs|ms|shri)\.?\s+)?[A-Za-z][a-z]+(?:\s+[A-Za-z][a-z]+){0,2})\s*\??$',
        question.strip(), re.IGNORECASE
    )
    _name_first_contact_match = None
    if not _contact_prefix_match:
        _name_first_contact_match = re.match(
            r'^((?:(?:dr|prof|mr|mrs|ms|shri)\.?\s+)?[A-Za-z][a-z]+(?:\s+(?!(?:phone|contact|mobile|email|call|cell|number|no|info|details)\b)[A-Za-z][a-z]+){0,2})\s+'
            r'(?:(?:phone|contact|mobile|email|call|cell|number)(?:\s+(?:number|no\.?|info|information|details|address|id))?)\s*\??$',
            question.strip(), re.IGNORECASE
        )

    if _contact_prefix_match or _name_first_contact_match:
        matched_name = (_contact_prefix_match or _name_first_contact_match).group(1).strip()
        return f"{matched_name} MITS Gwalior phone mobile email contact designation faculty professor staff"

    is_name_query = any(q.startswith(p) for p in _PERSON_TITLE_PREFIXES)

    # Also detect "who is X" / "how is X" / "what is X" patterns where X is a person name
    _who_match = re.match(
        r'^(?:who|how|what)\s+(?:is|was|are)\s+(?:the\s+)?([A-Za-z][a-z]+(?:\s+[A-Za-z][a-z]+){0,2})$',
        question.strip(), re.IGNORECASE
    )
    if _who_match and not any(kw in q for kw in (
        "mits", "gwalior", "department", "dept", "course", "fee", "hostel",
        "placement", "admission", "scholarship", "campus", "head", "hod"
    )):
        is_name_query = True

    # Also detect bare name: short (1-3 words), no question/topic words
    # Works for BOTH Title Case ("Mahesh Parmar") AND lowercase ("mahesh parmar")
    _TOPIC_KEYWORDS = {
        # Question / filler words
        "what", "who", "how", "where", "when", "why", "which", "tell", "explain",
        "describe", "list", "show", "give", "can", "does", "is", "are", "do", "me", "about",
        # MITS-specific topic words
        "mits", "gwalior", "department", "dept", "course", "fee", "hostel",
        "placement", "admission", "scholarship", "campus", "head", "hod",
        "lab", "library", "exam", "syllabus", "club", "sports", "bus",
        "faculty", "faculties", "student", "college", "university",
    }
    words = q.split()
    if (not is_name_query
            and 1 <= len(words) <= 3
            and not any(w in _TOPIC_KEYWORDS for w in words)):
        is_name_query = True  # Looks like a bare name or entity (e.g. "mahesh parmar", "Atul Chauhan")

    if is_name_query:
        # Strip the who/what/how prefix if present, keep just the name part
        name_part = re.sub(
            r'^(?:who|how|what)\s+(?:is|was|are)\s+(?:the\s+)?',
            '', question.strip(), flags=re.IGNORECASE
        ).strip()
        name_part = re.sub(r'^(?:tell me about|about)\s+', '', name_part, flags=re.IGNORECASE).strip()
        return f"{name_part} MITS Gwalior faculty professor staff designation email contact"

    # ── 2. Detect "faculties/faculty of X department" pattern ─────────────
    # e.g. "tell me all the faculties of the csd department"
    dept_faculty_match = re.search(
        r'(?:faculty|faculties|professors?|teachers?|staff).*?(?:of|in|from)\s+(?:the\s+)?([a-z]+)\s+(?:dept|department)?',
        q
    )
    if dept_faculty_match:
        dept_key = dept_faculty_match.group(1).strip()
        if dept_key in _DEPT_FACULTY_EXPANSIONS:
            return f"{question} {_DEPT_FACULTY_EXPANSIONS[dept_key]}"

    # ── 3. Direct match for exact keywords ───────────────────────────────
    if q in MITS_QUERY_EXPANSIONS:
        return MITS_QUERY_EXPANSIONS[q]

    # ── 4. Only expand short, ambiguous queries ───────────────────────────
    if len(words) <= 5:
        # Check if a specific dept key is present (csd, cse, etc.)
        for dept_key, dept_expansion in _DEPT_FACULTY_EXPANSIONS.items():
            if dept_key in words:  # exact word match, not substring
                return f"{question} {dept_expansion}"

        # Check MITS topic expansions
        for key, expansion in MITS_QUERY_EXPANSIONS.items():
            if key in ["mits", "about mits", "mits gwalior", "faculties", "faculty"]:
                continue
            if key in q:
                return f"{question} {expansion}"

        # If no specific topic matched, just ensure MITS context is appended if missing
        if "mits" not in q and "gwalior" not in q:
            return f"MITS Gwalior {question} details"

    return question



def _is_https_request(req: Optional[Request]) -> bool:
    if req is None:
        return False
    forwarded_proto = (req.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if forwarded_proto == "https":
        return True
    return str(getattr(req.url, "scheme", "")).lower() == "https"


def _attach_guest_credentials(
    response: Response,
    guest_token: Optional[str],
    conversation_id: Optional[str] = None,
    req: Optional[Request] = None,
) -> None:
    """Attach server-signed guest ownership token cookie and headers when issued."""
    is_https = _is_https_request(req)
    if guest_token:
        response.set_cookie(
            key=GUEST_COOKIE_NAME,
            value=guest_token,
            max_age=settings.GUEST_IDENTITY_TTL_SECONDS,
            httponly=True,
            secure=is_https,
            samesite="none" if is_https else "lax",
            path="/",
        )
        response.headers["X-Guest-Token"] = guest_token
    if conversation_id:
        response.headers["X-Conversation-Id"] = conversation_id


def _resolve_actor_with_guest_fallback(req: Request) -> tuple[dict, Optional[str]]:
    """Resolve verified actor identity, minting a signed guest identity if unauthenticated & no cookie/header."""
    actor = get_actor_identity_from_request(req)
    new_guest_token: Optional[str] = None
    if not actor["owner_id"]:
        guest_owner_id, new_guest_token = create_guest_identity()
        actor = {
            **actor,
            "owner_id": guest_owner_id,
            "guest_owner_id": guest_owner_id,
        }
    return actor, new_guest_token


def _serialize_conversation_summary(conv: Conversation) -> ConversationSummaryItem:
    return ConversationSummaryItem(
        id=conv.id,
        title=conv.title,
        summary=conv.summary,
        message_count=conv.message_count or 0,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        last_message_at=conv.last_message_at,
    )


@router.post("/conversations", response_model=ConversationDetailResponse)
async def create_conversation_endpoint(
    body: Optional[ConversationCreate] = None,
    req: Request = None,
    resp: Response = None,
    db: AsyncSession = Depends(get_db),
):
    """Create a new persistent conversation owned by the authenticated user or verified guest."""
    actor, new_guest_token = _resolve_actor_with_guest_fallback(req)
    title = (body.title if body and body.title else "New Conversation").strip() or "New Conversation"
    try:
        conv = Conversation(
            id=str(uuid.uuid4()),
            user_id=actor["owner_id"],
            title=title[:255],
            message_count=0,
            summary_token_count=0,
        )
        db.add(conv)
        await db.flush()
        await db.refresh(conv)
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        logger.warning(f"PostgreSQL unavailable on create_conversation ({e}); using fallback store")
        conv, _ = fallback_store.resolve_or_create_conversation(
            conversation_id=None,
            owner_id=actor["owner_id"],
            first_message=title,
            create_if_missing=True,
        )
        conv.title = title[:255]

    _attach_guest_credentials(resp, new_guest_token, conv.id, req=req)
    return ConversationDetailResponse(
        conversation=_serialize_conversation_summary(conv),
        messages=[],
        guest_token=new_guest_token,
    )


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations_endpoint(
    req: Request,
    resp: Response,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Return active persistent conversations owned strictly by the verified caller."""
    actor = get_actor_identity_from_request(req)
    if not actor["owner_id"]:
        return ConversationListResponse(conversations=[], total=0)
    try:
        convs, total = await list_conversations(db, actor["owner_id"], limit=limit, offset=offset)
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        logger.warning(f"PostgreSQL unavailable on list_conversations ({e}); using fallback store")
        convs, total = fallback_store.list_conversations(actor["owner_id"], limit=limit, offset=offset)

    return ConversationListResponse(
        conversations=[_serialize_conversation_summary(c) for c in convs],
        total=total,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation_endpoint(
    conversation_id: str,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Return conversation metadata and chronological messages strictly for its owner."""
    actor = get_actor_identity_from_request(req)
    if not actor["owner_id"]:
        raise HTTPException(status_code=401, detail="Authentication or verified guest session required")
    try:
        conv, msgs = await get_conversation_detail(db, conversation_id, actor["owner_id"])
    except ConversationNotFoundError:
        # Also check fallback store in case conversation was created while DB was down
        try:
            conv, msgs = fallback_store.get_conversation_detail(conversation_id, actor["owner_id"])
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except ConversationAccessError:
        raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        try:
            conv, msgs = fallback_store.get_conversation_detail(conversation_id, actor["owner_id"])
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")

    return ConversationDetailResponse(
        conversation=_serialize_conversation_summary(conv),
        messages=[
            ChatMessageItem(
                id=m.id,
                conversation_id=m.conversation_id,
                role=m.role,
                content=m.content,
                metadata=m.metadata_json,
                token_count=m.token_count or 0,
                sequence_num=m.sequence_num or 0,
                created_at=m.created_at,
            )
            for m in msgs
        ],
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummaryItem)
async def rename_conversation_endpoint(
    conversation_id: str,
    body: ConversationUpdate,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Rename an owned conversation."""
    actor = get_actor_identity_from_request(req)
    if not actor["owner_id"]:
        raise HTTPException(status_code=401, detail="Authentication or verified guest session required")
    try:
        conv = await rename_conversation(db, conversation_id, actor["owner_id"], body.title)
        await db.refresh(conv)
        return _serialize_conversation_summary(conv)
    except ConversationNotFoundError:
        try:
            conv = fallback_store.rename_conversation(conversation_id, actor["owner_id"], body.title)
            return _serialize_conversation_summary(conv)
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except ConversationAccessError:
        raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        try:
            conv = fallback_store.rename_conversation(conversation_id, actor["owner_id"], body.title)
            return _serialize_conversation_summary(conv)
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")


@router.delete("/conversations/{conversation_id}")
async def delete_conversation_endpoint(
    conversation_id: str,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Delete an owned conversation, its message history, Redis cache, and LangGraph checkpoints."""
    actor = get_actor_identity_from_request(req)
    if not actor["owner_id"]:
        raise HTTPException(status_code=401, detail="Authentication or verified guest session required")
    checkpointer = getattr(req.app.state, "checkpointer", None) or get_graph_checkpointer()
    try:
        await delete_conversation(db, conversation_id, actor["owner_id"], checkpointer=checkpointer)
    except ConversationNotFoundError:
        try:
            fallback_store.delete_conversation(conversation_id, actor["owner_id"])
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except ConversationAccessError:
        raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        try:
            fallback_store.delete_conversation(conversation_id, actor["owner_id"])
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    return {"status": "deleted", "conversation_id": conversation_id}


@router.post("/conversations/claim")
async def claim_guest_conversations_endpoint(
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Safely transfer conversations & memories owned by a verified signed guest token to the logged-in user."""
    actor = get_actor_identity_from_request(req)
    if not actor["is_authenticated"] or not actor["email"]:
        raise HTTPException(status_code=401, detail="Authenticated user required")
    guest_owner = actor.get("guest_owner_id")
    if not guest_owner or not guest_owner.startswith("guest:"):
        return {"claimed_conversations": 0}

    target_owner = actor["owner_id"]
    res = await db.execute(
        update(Conversation)
        .where(Conversation.user_id == guest_owner, Conversation.deleted_at.is_(None))
        .values(user_id=target_owner)
    )
    await db.execute(update(ChatMessage).where(ChatMessage.user_id == guest_owner).values(user_id=target_owner))
    await db.execute(update(ChatHistory).where(ChatHistory.user_id == guest_owner).values(user_id=target_owner))
    await db.execute(update(UserMemory).where(UserMemory.user_id == guest_owner).values(user_id=target_owner))
    return {"claimed_conversations": int(res.rowcount or 0)}


@router.get("/memories", response_model=UserMemoryListResponse)
async def list_memories_endpoint(
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """List long-term personal memories strictly for the verified caller."""
    actor = get_actor_identity_from_request(req)
    if not actor["owner_id"]:
        return UserMemoryListResponse(memories=[], total=0)
    items = await list_user_memories(db, actor["owner_id"])
    return UserMemoryListResponse(
        memories=[
            UserMemoryItem(
                id=m.id,
                memory_type=m.memory_type,
                content=m.content,
                canonical_key=m.canonical_key,
                importance_score=m.importance_score,
                source_conversation_id=m.source_conversation_id,
                expires_at=m.expires_at,
                created_at=m.created_at,
                updated_at=m.updated_at,
            )
            for m in items
        ],
        total=len(items),
    )


@router.delete("/memories/{memory_id}")
async def delete_memory_endpoint(
    memory_id: str,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Delete a specific long-term memory strictly owned by the caller."""
    actor = get_actor_identity_from_request(req)
    if not actor["owner_id"]:
        raise HTTPException(status_code=401, detail="Authentication or verified guest session required")
    deleted = await delete_user_memory(db, memory_id, actor["owner_id"])
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"status": "deleted", "id": memory_id}


@router.post("/", response_model=ChatResponse)
@router.post("", response_model=ChatResponse, include_in_schema=False)
async def chat(
    request: ChatRequest,
    req: Request,
    resp: Response,
    db: AsyncSession = Depends(get_db),
):
    """Process a user question through the persistent LangGraph workflow."""
    await rate_limit_middleware(req)

    is_safe, reason = check_input_safety(request.question)
    if not is_safe:
        raise HTTPException(status_code=400, detail=reason)

    actor, new_guest_token = _resolve_actor_with_guest_fallback(req)
    requested_conv_id = request.conversation_id or request.session_id
    db_available = True
    try:
        conv, _ = await resolve_or_create_conversation(
            db=db,
            conversation_id=requested_conv_id,
            owner_id=actor["owner_id"],
            first_message=request.question,
            create_if_missing=True,
        )
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail="Conversation not found")
    except ConversationAccessError:
        raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        db_available = False
        logger.warning(f"PostgreSQL unavailable on POST /api/chat ({e}); using fallback store")
        try:
            conv, _ = fallback_store.resolve_or_create_conversation(
                conversation_id=requested_conv_id,
                owner_id=actor["owner_id"],
                first_message=request.question,
                create_if_missing=True,
            )
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")

    response_payload = await process_chat(
        question=request.question,
        session_id=conv.id,
        db=db if db_available else None,
        debug=request.debug,
        student_email=actor["email"],
        student_name=actor["name"],
        owner_id=actor["owner_id"],
        is_authenticated=actor["is_authenticated"],
        greeting_resolver=get_generic_response,
        guest_token=new_guest_token,
        db_available=db_available,
    )
    _attach_guest_credentials(resp, new_guest_token, conv.id, req=req)
    return response_payload


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Stream chat response tokens via the unified persistent LangGraph workflow."""
    await rate_limit_middleware(req)

    is_safe, reason = check_input_safety(request.question)
    if not is_safe:
        raise HTTPException(status_code=400, detail=reason)

    actor, new_guest_token = _resolve_actor_with_guest_fallback(req)
    requested_conv_id = request.conversation_id or request.session_id
    db_available = True
    try:
        conv, _ = await resolve_or_create_conversation(
            db=db,
            conversation_id=requested_conv_id,
            owner_id=actor["owner_id"],
            first_message=request.question,
            create_if_missing=True,
        )
        await db.commit()
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail="Conversation not found")
    except ConversationAccessError:
        raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        db_available = False
        logger.warning(f"PostgreSQL unavailable on POST /api/chat/stream ({e}); using fallback store")
        try:
            conv, _ = fallback_store.resolve_or_create_conversation(
                conversation_id=requested_conv_id,
                owner_id=actor["owner_id"],
                first_message=request.question,
                create_if_missing=True,
            )
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")

    conv_id = conv.id
    owner_id = actor["owner_id"]
    student_email = actor["email"]
    student_name = actor["name"]
    is_authenticated = actor["is_authenticated"]

    async def _run_stream(stream_db: Optional[AsyncSession], trace: Any, db_ok: bool):
        sent_done = False
        try:
            async for evt in stream_chat_pipeline(
                question=request.question,
                conversation_id=conv_id,
                owner_id=owner_id,
                db=stream_db,
                student_email=student_email,
                student_name=student_name,
                is_authenticated=is_authenticated,
                debug=request.debug,
                langfuse_trace=trace,
                greeting_resolver=get_generic_response,
                guest_token=new_guest_token,
                db_available=db_ok,
            ):
                evt_type = evt.get("type")
                if evt_type == "token":
                    tok = evt.get("content", "")
                    if tok:
                        yield f"data: {tok.replace(chr(10), chr(92) + 'n')}\n\n"
                elif evt_type == "status":
                    # Emit valid SSE comment heartbeat so edge/mobile proxies don't idle-timeout during retrieval
                    yield ": keepalive\n\n"
                elif evt_type == "meta":
                    yield f"data: {json.dumps(evt)}\n\n"
                elif evt_type == "done":
                    sent_done = True
                    yield "data: [DONE]\n\n"
            if stream_db is not None and db_ok:
                await stream_db.commit()
        except Exception as e:
            if stream_db is not None:
                try:
                    await stream_db.rollback()
                except Exception:
                    pass
            logger.error(f"Streaming LangGraph execution failed: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'message': 'An error occurred generating your response.'})}\n\n"
            if not sent_done:
                yield "data: [DONE]\n\n"
            return

        if not sent_done:
            yield "data: [DONE]\n\n"

    async def event_generator():
        yield ": stream-open\n\n"
        with trace_stream(
            name="chat-stream",
            session_id=conv_id,
            user_input={"question": request.question, "conversation_id": conv_id},
        ) as trace:
            if db_available:
                async with async_session() as stream_db:
                    async for chunk in _run_stream(stream_db, trace, True):
                        yield chunk
            else:
                async for chunk in _run_stream(None, trace, False):
                    yield chunk

    stream_resp = StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Content-Type": "text/event-stream; charset=utf-8",
            "X-Conversation-Id": conv_id,
        },
    )
    _attach_guest_credentials(stream_resp, new_guest_token, conv_id, req=req)
    return stream_resp


@router.post("/{chat_id}/feedback")
async def submit_feedback(
    chat_id: str,
    feedback: FeedbackRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Submit detailed feedback on a chat response.
    
    - Ratings 1-2: logged as low quality, triggers improvement hints.
    - was_solved flag stored separately for resolution tracking.
    - category tag (wrong_info, incomplete, good, excellent) stored for analysis.
    """
    from sqlalchemy import select
    from app.models.schemas import FeedbackResponse
    from fastapi import HTTPException

    # The frontend passes session_id as chat_id. Find the latest chat turn for this session (or exact chat ID).
    result = await db.execute(
        select(ChatHistory)
        .where((ChatHistory.id == chat_id) | (ChatHistory.session_id == chat_id))
        .order_by(ChatHistory.created_at.desc())
        .limit(1)
    )
    history_record = result.scalar_one_or_none()

    if not history_record:
        raise HTTPException(status_code=404, detail="Chat history not found")

    actor = get_actor_identity_from_request(req)
    if (
        history_record.user_id
        and not history_record.user_id.startswith("legacy:")
        and actor["owner_id"] != history_record.user_id
    ):
        raise HTTPException(status_code=403, detail="You do not have access to rate this conversation turn")

    actual_chat_id = history_record.id
    is_helpful = feedback.rating >= 4

    # Update was_helpful on ChatHistory
    history_record.was_helpful = is_helpful

    # Check for existing feedback
    fb_result = await db.execute(
        select(ChatFeedback).where(ChatFeedback.chat_id == actual_chat_id)
    )
    existing_fb = fb_result.scalar_one_or_none()

    from app.services.rl_service import compute_reward, apply_chunk_feedback, record_rl_event
    new_reward = compute_reward(feedback.rating, feedback.was_solved, feedback.category)
    old_reward = (
        compute_reward(existing_fb.rating, existing_fb.was_solved, existing_fb.category)
        if existing_fb
        else 0.0
    )
    reward_delta = new_reward - old_reward

    if existing_fb:
        existing_fb.rating = feedback.rating
        existing_fb.feedback_text = feedback.feedback_text
        existing_fb.was_solved = feedback.was_solved
        existing_fb.category = feedback.category
    else:
        # Create detailed feedback record
        fb = ChatFeedback(
            chat_id=actual_chat_id,
            rating=feedback.rating,
            feedback_text=feedback.feedback_text,
            was_solved=feedback.was_solved,
            category=feedback.category,
        )
        db.add(fb)

    cited_ids = [
        c.get("chunk_id") or c.get("id")
        for c in (history_record.citations or [])
        if isinstance(c, dict)
    ]
    chunks_affected = await apply_chunk_feedback(
        db,
        cited_ids,
        reward_delta=reward_delta,
        is_new_vote=(existing_fb is None),
        new_reward=new_reward,
    )

    # Low-rating auto-improvement: evict bad cached answer & flag for admin review
    suggestions_enabled = False
    cache_evicted = False
    if feedback.rating <= 2:
        from app.services.cache_service import invalidate_cached_response
        await invalidate_cached_response(history_record.question)
        cache_evicted = True
        logger.warning(
            f"LOW QUALITY RESPONSE flagged | session/chat={chat_id} | actual_chat_id={actual_chat_id} | "
            f"rating={feedback.rating} | category={feedback.category} | "
            f"solved={feedback.was_solved} | note='{feedback.feedback_text}'"
        )
        suggestions_enabled = True

    from app.core.security import get_student_email_from_request
    user_ident = get_student_email_from_request(req) or f"session:{history_record.session_id[:8]}"
    await record_rl_event(
        db,
        chat_id=actual_chat_id,
        session_id=history_record.session_id,
        user_identifier=user_ident,
        intent=history_record.intent,
        rating=feedback.rating,
        reward=new_reward,
        reward_delta=reward_delta,
        chunks_affected=chunks_affected,
        cache_evicted=cache_evicted,
        feedback_text=feedback.feedback_text,
    )

    await db.flush()

    msg = "Thank you! Your feedback helps us improve MITS Copilot."
    if not is_helpful:
        msg = "Sorry this didn't help. We've logged this for review and will improve the answer."

    return FeedbackResponse(status="ok", message=msg, suggestions_enabled=suggestions_enabled)


# ── Student Authentication & History Endpoints ───────────

@router.post("/auth/student/google")
@router.post("/auth/google")
async def student_google_login(body: GoogleVerifyRequest):
    """
    Verify student Google OAuth ID token.
    Allows normal students with any Google account (@gmail.com or @mitsgwalior.in) to log in.
    """
    credential = body.credential.strip()
    if not credential:
        raise HTTPException(status_code=400, detail="Missing Google credential")

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": credential},
            )
            if resp.status_code != 200:
                raise HTTPException(status_code=401, detail="Invalid Google token")
            info = resp.json()

        aud = info.get("aud")
        if aud != settings.GOOGLE_CLIENT_ID:
            raise HTTPException(status_code=401, detail="Google Client ID mismatch")

        email = info.get("email", "").lower()
        if not email:
            raise HTTPException(status_code=401, detail="Email not found in Google account")

        user_info = {
            "email": email,
            "name": info.get("name", email.split("@")[0]),
            "picture": info.get("picture", ""),
            "role": "student",
            "is_mits_student": email.endswith("@mitsgwalior.in"),
        }

        # Issue student JWT token for persistence
        token = create_access_token(
            data={"sub": email, "role": "student", "name": user_info["name"]}
        )

        return {
            "status": "success",
            "token": token,
            "user": user_info,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Student Google auth error: {e}")
        raise HTTPException(status_code=500, detail=f"Authentication failed: {str(e)}")


@router.get("/history/{session_id}")
async def get_session_history(
    session_id: str,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Fetch chronological turns strictly for verified conversation owner."""
    actor = get_actor_identity_from_request(req)
    if not actor["owner_id"]:
        raise HTTPException(status_code=401, detail="Authentication or verified guest session required")
    try:
        conv, msgs = await get_conversation_detail(db, session_id, actor["owner_id"])
    except ConversationNotFoundError:
        try:
            conv, msgs = fallback_store.get_conversation_detail(session_id, actor["owner_id"])
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except ConversationAccessError:
        raise HTTPException(status_code=403, detail="You do not have access to this conversation")
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        try:
            conv, msgs = fallback_store.get_conversation_detail(session_id, actor["owner_id"])
        except ConversationNotFoundError:
            raise HTTPException(status_code=404, detail="Conversation not found")
        except ConversationAccessError:
            raise HTTPException(status_code=403, detail="You do not have access to this conversation")

    pairs = []
    pending_q = None
    for m in msgs:
        if m.role == "user":
            pending_q = m
        elif m.role == "assistant":
            pairs.append(
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "question": pending_q.content if pending_q else "",
                    "answer": m.content,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
            )
            pending_q = None
    return pairs

