"""
Chat API endpoint — the primary user-facing endpoint.
Routes questions through the LangGraph pipeline with structured responses.
"""

import uuid
import logging
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import httpx

from app.models.schemas import ChatRequest, ChatResponse, FeedbackRequest, FeedbackResponse, GoogleVerifyRequest
from app.models.database import ChatHistory, ChatFeedback, get_db
from app.services.rag_pipeline import process_chat
from app.services.llm_service import generate_response_stream
from app.services.pgvector_store import get_pgvector_store
from app.services.embeddings import generate_embedding
from app.services.observability import trace_feedback
from app.core.rate_limiter import rate_limit_middleware
from app.core.content_filter import check_input_safety
from app.core.security import create_access_token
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



@router.post("/", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Process a user question and return an AI-generated answer with citations."""
    await rate_limit_middleware(req)

    # Content safety check
    is_safe, reason = check_input_safety(request.question)
    if not is_safe:
        return ChatResponse(
            answer=reason,
            session_id=request.session_id or str(uuid.uuid4()),
            response_time_ms=0,
            confidence=0.0,
            model_used="filter",
            intent="blocked",
        )

    session_id = request.session_id or str(uuid.uuid4())
    
    # ── Pre-NLP: Normalization, Spell Check & Interrogative Parsing ──
    from app.services.nlp_preprocessor import preprocess_query
    from app.services.nlp_postprocessor import postprocess_response
    nlp_info = preprocess_query(request.question)
    clean_question = nlp_info["clean_query"]

    # ── Fast-path for greetings ──────────────────────────────
    generic_ans = get_generic_response(clean_question)
    if generic_ans:
        import time
        history = ChatHistory(
            session_id=session_id,
            question=request.question,
            answer=generic_ans,
            intent="greeting",
            model_used="hardcoded",
            confidence=1.0,
            citations=[],
            response_time_ms=5,
        )
        db.add(history)
        await db.flush()
        return ChatResponse(
            answer=generic_ans,
            citations=[],
            session_id=session_id,
            response_time_ms=5,
            confidence=1.0,
            model_used="hardcoded",
            intent="greeting",
        )

    from app.core.security import get_student_email_from_request
    student_user_id = get_student_email_from_request(req)
    response = await process_chat(clean_question, session_id, db=db, debug=request.debug, student_email=student_user_id)

    # Log to database
    history = ChatHistory(
        session_id=session_id,
        question=request.question,
        answer=response.answer,
        intent=response.intent,
        model_used=response.model_used,
        confidence=response.confidence,
        citations=[c.model_dump() for c in response.citations],
        relevance_score=response.citations[0].relevance_score if response.citations else None,
        response_time_ms=response.response_time_ms,
    )
    db.add(history)
    await db.flush()

    return response


@router.post("/stream")
async def chat_stream(
    request: ChatRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
):
    """Stream chat response tokens for real-time UI updates."""
    await rate_limit_middleware(req)

    # Content safety check
    is_safe, reason = check_input_safety(request.question)
    if not is_safe:
        async def error_stream():
            yield f"data: {reason}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(error_stream(), media_type="text/event-stream")

    from sqlalchemy import select, or_
    from app.models.database import FAQEntry

    # ── Pre-NLP: Normalization, Spell Check & Interrogative Parsing ──
    from app.services.nlp_preprocessor import preprocess_query
    from app.services.nlp_postprocessor import postprocess_response

    nlp_info = preprocess_query(request.question)
    clean_question = nlp_info["clean_query"]
    retrieval_enriched = nlp_info["retrieval_query"]

    # Smarter FAQ matching: check if any significant word from the question matches
    question_clean = clean_question.lower().strip()
    # Split into meaningful keywords (ignore short stopwords)
    keywords = [w for w in question_clean.split() if len(w) > 3]
    
    faq = None
    if keywords:
        # Try exact substring match first
        exact_result = await db.execute(
            select(FAQEntry)
            .where(FAQEntry.question.ilike(f"%{question_clean}%"))
            .where(FAQEntry.is_active == True)
            .order_by(FAQEntry.priority.desc())
            .limit(1)
        )
        faq = exact_result.scalar_one_or_none()

    from app.core.security import get_student_email_from_request
    chatbot_user_id = get_student_email_from_request(req)

    async def event_generator():
        import time
        import uuid
        from app.services.observability import trace_stream, trace_span, trace_generation
        from app.models.database import ChatHistory
        from app.config import get_settings
        
        settings = get_settings()
        start_t = time.time()
        intent = "general"  # default; overwritten after classify_intent
        
        # ── Fast-path for greetings ──────────────────────────────
        generic_ans = get_generic_response(clean_question)
        if generic_ans:
            import asyncio
            # Stream word by word with proper spaces
            words = generic_ans.split(" ")
            for i, word in enumerate(words):
                await asyncio.sleep(0.008)
                token = word if i == len(words) - 1 else word + " "
                safe_token = token.replace("\n", "\\n")
                yield f"data: {safe_token}\n\n"

            history = ChatHistory(
                session_id=request.session_id or str(uuid.uuid4()),
                question=request.question,
                answer=generic_ans,
                intent="greeting",
                model_used="hardcoded",
                confidence=1.0,
                citations=[],
                response_time_ms=int((time.time() - start_t) * 1000),
            )
            db.add(history)
            await db.commit()
            yield "data: [DONE]\n\n"
            return

        with trace_stream(name="chat-stream", session_id=request.session_id, user_input={"question": request.question, "clean_question": clean_question}) as trace:
            if faq:
                import asyncio
                full_text = faq.answer
                # Stream FAQ answer word by word with proper spaces
                words = full_text.split(" ")
                for i, word in enumerate(words):
                    await asyncio.sleep(0.008)
                    token = word if i == len(words) - 1 else word + " "
                    safe_token = token.replace("\n", "\\n")
                    yield f"data: {safe_token}\n\n"

                if trace:
                    trace.update(output=full_text)

                elapsed = int((time.time() - start_t) * 1000)
                history = ChatHistory(
                    session_id=request.session_id or str(uuid.uuid4()),
                    question=request.question,
                    answer=full_text,
                    intent=faq.category or "faq",
                    model_used="faq",
                    confidence=1.0,
                    citations=[{"title": "MITS FAQ Database"}],
                    response_time_ms=elapsed,
                )
                db.add(history)
                await db.commit()

                yield "data: [DONE]\n\n"
                return

            # ── Redis L1/L2 Cache Check (before running RAG/LLM) ──
            from app.services.cache_service import get_cached_response, set_cached_response
            cached = await get_cached_response(request.question) or await get_cached_response(clean_question)
            if cached and cached.get("answer"):
                import asyncio
                cached_ans = cached["answer"]
                words = cached_ans.split(" ")
                for i, word in enumerate(words):
                    await asyncio.sleep(0.005)
                    token = word if i == len(words) - 1 else word + " "
                    yield f"data: {token.replace(chr(10), chr(92) + 'n')}\n\n"

                elapsed = int((time.time() - start_t) * 1000)
                history = ChatHistory(
                    session_id=request.session_id or str(uuid.uuid4()),
                    question=request.question,
                    answer=cached_ans[:10000],
                    intent=cached.get("intent", "general"),
                    model_used=cached.get("model_used", "cache"),
                    confidence=cached.get("confidence", 1.0),
                    citations=cached.get("citations", []),
                    response_time_ms=elapsed,
                )
                db.add(history)
                await db.commit()
                import json as _json
                yield f"data: {_json.dumps({'type': 'meta', 'chat_id': history.id})}\n\n"
                yield "data: [DONE]\n\n"
                return

            # ── Full RAG pipeline for streaming ─────────────────
            with trace_span(trace, name="query-rewrite", span_input=clean_question) as span:
                from app.services.query_rewriter import rewrite_query
                from app.services.intent_router import classify_intent
                intent_result = classify_intent(clean_question)
                intent = intent_result.get("intent", "general")

                # ── MITS NbN Portal Tool Calling & Status Stream ──────────
                if intent_result.get("is_personal_nbn"):
                    import asyncio
                    from app.services.chatbot_tools import execute_nbn_tool
                    from app.services.llm_service import generate_nbn_response_stream, _clean_answer_text
                    from app.services.memory import get_session_context, format_memory_for_prompt, save_turn

                    tool_name = intent_result.get("nbn_tool") or "get_application_history"
                    tool_result = await execute_nbn_tool(
                        tool_name=tool_name,
                        chatbot_user_id=chatbot_user_id,
                        db=db,
                        session_id=request.session_id,
                        pending_query=request.question,
                    )

                    if tool_result.get("requires_auth"):
                        msg = (
                            "🔒 **Student Login Required**\n\n"
                            "To check your live application status on the MITS NbN Portal, please log in with your student account first using the **Student Sign In** button above."
                        )
                        words = msg.split(" ")
                        for i, word in enumerate(words):
                            await asyncio.sleep(0.008)
                            token = word if i == len(words) - 1 else word + " "
                            safe_token = token.replace("\n", "\\n")
                            yield f"data: {safe_token}\n\n"
                        yield "data: [DONE]\n\n"
                        return

                    if tool_result.get("requires_nbn_link"):
                        auth_url = tool_result.get("auth_url", "/api/auth/nbn/authorize")
                        msg = (
                            "🔗 **Connect Your MITS NbN Account**\n\n"
                            "To view your personal application records (No-Dues, NOC, and Bonafide certificates), "
                            "please connect your chatbot account with your **MITS NbN Portal** account.\n\n"
                            f"👉 **[Connect MITS NbN Account]({auth_url})**\n\n"
                            "*(Account linking happens once. After clicking Allow, your application status will be accessible directly in chat.)*"
                        )
                        words = msg.split(" ")
                        for i, word in enumerate(words):
                            await asyncio.sleep(0.008)
                            token = word if i == len(words) - 1 else word + " "
                            safe_token = token.replace("\n", "\\n")
                            yield f"data: {safe_token}\n\n"
                        yield "data: [DONE]\n\n"
                        return

                    if tool_result.get("error"):
                        err_msg = (
                            f"⚠️ **MITS NbN Portal Notice**\n\n"
                            f"{tool_result.get('error')}\n\n"
                            f"You can also check your applications directly on the [MITS NbN Portal](https://nbn.mitsgwalior.in)."
                        )
                        words = err_msg.split(" ")
                        for i, word in enumerate(words):
                            await asyncio.sleep(0.008)
                            token = word if i == len(words) - 1 else word + " "
                            safe_token = token.replace("\n", "\\n")
                            yield f"data: {safe_token}\n\n"
                        yield "data: [DONE]\n\n"
                        return

                    # Live NbN data retrieved successfully
                    nbn_data = tool_result.get("data", {})
                    memory_ctx = await get_session_context(request.session_id or "")
                    memory_context = format_memory_for_prompt(memory_ctx)

                    context_chunks = []
                    if intent_result.get("is_mixed"):
                        try:
                            store = get_pgvector_store()
                            emb = await generate_embedding(clean_question)
                            context_chunks = await store.hybrid_search(
                                db=db,
                                query=clean_question,
                                query_embedding=emb,
                                top_k=4,
                                category="noc",
                            )
                        except Exception as e:
                            logger.warning(f"Could not retrieve RAG chunks for mixed query: {e}")

                    full_text = ""
                    async for token in generate_nbn_response_stream(
                        question=clean_question,
                        nbn_data=nbn_data,
                        context_chunks=context_chunks if context_chunks else None,
                        memory_context=memory_context,
                    ):
                        full_text += token
                        safe_token = token.replace("\n", "\\n")
                        yield f"data: {safe_token}\n\n"

                    yield "data: [DONE]\n\n"

                    clean_ans = _clean_answer_text(full_text)
                    if request.session_id:
                        await save_turn(request.session_id, request.question, clean_ans[:400])

                    active_model = getattr(settings, "GROQ_MODEL", "qwen/qwen3.8-27b")
                    history = ChatHistory(
                        session_id=request.session_id or str(uuid.uuid4()),
                        question=request.question,
                        answer=clean_ans[:10000],
                        intent=intent,
                        model_used=active_model,
                        confidence=0.98,
                        citations=[{
                            "id": "nbn-api",
                            "title": "MITS NbN Portal (Live API)",
                            "filename": "MITS NbN Live Application Records",
                            "source_type": "nbn_api",
                            "trust_score": 1.0,
                        }],
                    )
                    db.add(history)
                    await db.commit()
                    return

                # Step 0: Expand vague short queries BEFORE rewriting
                expanded_query = expand_vague_query(clean_question)
                if expanded_query != clean_question:
                    logger.info(f"Query expanded: '{clean_question}' → '{expanded_query}'")

                # Step 1: LLM-based rewrite or Multi-Query Generation
                from app.services.query_rewriter import rewrite_query, generate_multi_queries
                if expanded_query == clean_question:
                    # If not a short query, generate variations for better recall
                    multi_queries = await generate_multi_queries(clean_question)
                    if retrieval_enriched and retrieval_enriched not in multi_queries:
                        multi_queries.append(retrieval_enriched)
                    rewritten_query = multi_queries[0] if multi_queries else clean_question
                else:
                    rewritten_query = expanded_query
                    multi_queries = [clean_question, expanded_query] if clean_question != expanded_query else [expanded_query]
                    if retrieval_enriched and retrieval_enriched not in multi_queries:
                        multi_queries.append(retrieval_enriched)

                if span:
                    span.end(output={"queries_generated": multi_queries, "intent": intent})


            with trace_span(trace, name="multi-query-vector-search", span_input=multi_queries) as span:
                import asyncio
                store = get_pgvector_store()

                # ── Knowledge Graph expansion (matches graph.py) ──
                graph_chunks = []
                if settings.GRAPH_RETRIEVAL_ENABLED:
                    try:
                        from app.services.graph_retriever import retrieve_relationship_context, expand_query_with_graph
                        graph_chunks = await retrieve_relationship_context(db, clean_question)
                        expansion = await expand_query_with_graph(db, clean_question)
                        if expansion and multi_queries:
                            extra = " ".join(expansion[:8])
                            multi_queries[0] = f"{multi_queries[0]} {extra}".strip()
                    except Exception as e:
                        logger.warning(f"Stream graph expansion failed (degrading to hybrid only): {e}")
                        graph_chunks = []

                async def search_for_query(q_text: str):
                    emb = await generate_embedding(q_text)
                    return await store.hybrid_search(
                        db=db,
                        query=q_text,
                        query_embedding=emb,
                        top_k=settings.RETRIEVAL_TOP_K,
                        category=None,
                        graph_results=graph_chunks or None,
                    )

                # Search all queries sequentially (AsyncSession does not allow concurrent operations on the same session)
                search_results = []
                for q in multi_queries:
                    search_results.append(await search_for_query(q))
                
                # Deduplicate chunks by ID, keeping the highest RRF score
                unique_chunks = {}
                for result_list in search_results:
                    for chunk in result_list:
                        chunk_id = chunk["id"]
                        if chunk_id not in unique_chunks or chunk["rrf_score"] > unique_chunks[chunk_id]["rrf_score"]:
                            unique_chunks[chunk_id] = chunk

                context_chunks = list(unique_chunks.values())
                # Sort combined results by score before passing to reranker
                context_chunks.sort(key=lambda x: x.get("rrf_score", 0), reverse=True)

                if span:
                    span.end(output={
                        "documents_found": len(context_chunks),
                        "top_docs": [c.get("filename") for c in context_chunks[:3]]
                    })

            # Rerank to get the best RERANK_TOP_K chunks
            with trace_span(trace, name="rerank", span_input=clean_question) as span:
                from app.services.reranker import rerank
                if context_chunks:
                    context_chunks = rerank(
                        question=clean_question,
                        candidates=context_chunks,
                        top_k=settings.RERANK_TOP_K,
                    )
                if span:
                    span.end(output={"reranked_count": len(context_chunks)})

            from app.services.llm_service import build_rag_prompt
            from app.services.memory import get_session_context, format_memory_for_prompt
            memory_ctx = await get_session_context(request.session_id or "")
            memory_context = format_memory_for_prompt(memory_ctx)
            prompt = build_rag_prompt(clean_question, context_chunks, memory_context)
            
            # [OLLAMA — DISABLED] Originally: model=settings.OLLAMA_MODEL
            # [GROQ] Model used for streaming generation
            active_model = getattr(settings, "GROQ_MODEL", getattr(settings, "OLLAMA_MODEL", "qwen/qwen3.8-27b"))
            with trace_generation(trace, name="llm-generation", model=active_model, prompt=prompt) as gen:
                full_text = ""
                async for token in generate_response_stream(clean_question, context_chunks, memory_context):
                    full_text += token
                    # Escape newlines inside SSE data frame (SSE spec: each line is terminated by \n\n)
                    safe_token = token.replace("\n", "\\n")
                    yield f"data: {safe_token}\n\n"
                    
                if gen:
                    gen.end(output=full_text)
                
            if trace:
                trace.update(output=full_text)

            # Parse the full streamed text to extract clean answer + confidence
            from app.services.llm_service import _parse_structured_output, _clean_answer_text
            parsed_stream = _parse_structured_output(full_text)
            raw_answer = parsed_stream.get("answer", full_text)
            parsed_conf = parsed_stream.get("confidence", 0.5)

            # ── Post-NLP: Sanitization & Fallback Enrichment ─────
            post_result = postprocess_response(raw_answer, intent, parsed_conf, nlp_info)
            clean_answer = post_result["clean_answer"]

            # Save conversation turn to memory
            from app.services.memory import save_turn
            if request.session_id:
                await save_turn(request.session_id, request.question, clean_answer[:400])

            elapsed = int((time.time() - start_t) * 1000)

            # Confidence: use parsed value, but floor it by context trust
            if context_chunks:
                top_trust = float(context_chunks[0].get("trust_score", 0.5))
                trust_floor = 0.90 if top_trust >= 0.99 else (0.75 if top_trust >= 0.7 else 0.55)
                calc_conf = max(parsed_conf, trust_floor) if context_chunks else parsed_conf
            else:
                calc_conf = parsed_conf

            # ── Hallucination Guard (matches graph.py) ──
            from app.core.content_filter import add_hallucination_guard
            guarded_answer = add_hallucination_guard(clean_answer, calc_conf, bool(context_chunks))
            if len(guarded_answer) > len(clean_answer):
                suffix = guarded_answer[len(clean_answer):]
                yield f"data: {suffix.replace(chr(10), chr(92) + 'n')}\n\n"
                clean_answer = guarded_answer

            citations_payload = [{
                "id": c.get("id", ""),
                "chunk_id": c.get("id", ""),
                "chunk_index": c.get("chunk_index", 0),
                "title": c.get("filename", "Unknown"),
                "filename": c.get("filename", "Unknown"),
                "chunk_text": c.get("text") or c.get("chunk_text") or "",
                "category": c.get("category", ""),
                "relevance_score": round(c.get("rerank_score", c.get("score", 0)), 3),
                "source_type": c.get("source_type", ""),
                "trust_score": float(c.get("trust_score", 0.5)),
            } for c in context_chunks[:8]]

            history = ChatHistory(
                session_id=request.session_id or str(uuid.uuid4()),
                question=request.question,
                answer=clean_answer[:10000],  # Store complete clean answer, not raw JSON
                intent=intent,
                # [OLLAMA — DISABLED] Originally: model_used=settings.OLLAMA_MODEL,
                # [GROQ] Record active Groq model
                model_used=active_model,
                confidence=calc_conf,
                citations=citations_payload,
                response_time_ms=elapsed,
            )
            db.add(history)
            await db.commit()

            # ── Cache high-confidence answers for instant repeat hits ──
            if calc_conf >= 0.5 and active_model not in ("fallback", ""):
                await set_cached_response(request.question, {
                    "answer": clean_answer[:10000],
                    "citations": citations_payload,
                    "confidence": calc_conf,
                    "model_used": active_model,
                    "intent": intent,
                })

            import json as _json
            yield f"data: {_json.dumps({'type': 'meta', 'chat_id': history.id})}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Content-Type": "text/event-stream; charset=utf-8",
        },
    )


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
        await invalidate_cached_response(history_record.question, db)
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
async def get_session_history(session_id: str, db: AsyncSession = Depends(get_db)):
    """Fetch chat history turns for a student's session."""
    result = await db.execute(
        select(ChatHistory)
        .where(ChatHistory.session_id == session_id)
        .order_by(ChatHistory.created_at.asc())
    )
    rows = result.scalars().all()
    return [
        {
            "id": r.id,
            "question": r.question,
            "answer": r.answer,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]

