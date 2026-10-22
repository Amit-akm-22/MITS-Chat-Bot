"""
Chat API endpoint — the primary user-facing endpoint.
Routes questions through the LangGraph pipeline with structured responses.
"""

import uuid
import logging
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.schemas import ChatRequest, ChatResponse, FeedbackRequest
from app.models.database import ChatHistory, ChatFeedback, get_db
from app.services.rag_pipeline import process_chat
from app.services.llm_service import generate_response_stream
from app.services.pgvector_store import get_pgvector_store
from app.services.embeddings import generate_embedding
from app.services.observability import trace_feedback
from app.core.rate_limiter import rate_limit_middleware
from app.core.content_filter import check_input_safety

logger = logging.getLogger(__name__)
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
}

def expand_vague_query(question: str) -> str:
    """Expand a short/vague query into a richer retrieval query using MITS context."""
    q = question.lower().strip()
    
    # Direct match for exact keywords
    if q in MITS_QUERY_EXPANSIONS:
        return MITS_QUERY_EXPANSIONS[q]
        
    words = q.split()
    
    # Only expand short, ambiguous queries
    if len(words) <= 4:
        # Check if a specific topic key is present (skip generic 'mits' keys for partial matches)
        for key, expansion in MITS_QUERY_EXPANSIONS.items():
            if key in ["mits", "about mits", "mits gwalior"]:
                continue
            # If the topic is in the query (e.g., "mits library"), append expansion to preserve user words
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
    
    # ── Fast-path for greetings ──────────────────────────────
    generic_ans = get_generic_response(request.question)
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

    response = await process_chat(request.question, session_id, db=db, debug=request.debug)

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

    # Smarter FAQ matching: check if any significant word from the question matches
    question_clean = request.question.lower().strip()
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
        
        # NOTE: Removed the aggressive OR-based keyword matching because it was causing 
        # queries like 'mits deans' to match the generic 'What is MITS?' FAQ.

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
        generic_ans = get_generic_response(request.question)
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

        with trace_stream(name="chat-stream", session_id=request.session_id, user_input={"question": request.question}) as trace:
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


            # ── Full RAG pipeline for streaming ─────────────────
            with trace_span(trace, name="query-rewrite", span_input=request.question) as span:
                from app.services.query_rewriter import rewrite_query
                from app.services.intent_router import classify_intent
                intent_result = classify_intent(request.question)
                intent = intent_result.get("intent", "general")

                # Step 0: Expand vague short queries BEFORE rewriting
                # e.g. "mits" → "Madhav Institute of Technology and Science MITS Gwalior overview..."
                # e.g. "library" → "MITS Gwalior central library books digital resources facilities"
                expanded_query = expand_vague_query(request.question)
                if expanded_query != request.question:
                    logger.info(f"Query expanded: '{request.question}' → '{expanded_query}'")

                # Step 1: LLM-based rewrite or Multi-Query Generation
                from app.services.query_rewriter import rewrite_query, generate_multi_queries
                if expanded_query == request.question:
                    # If not a short query, generate 3 variations for better recall
                    multi_queries = await generate_multi_queries(request.question)
                    rewritten_query = multi_queries[0] if multi_queries else request.question
                else:
                    rewritten_query = expanded_query
                    multi_queries = [expanded_query]

                if span:
                    span.end(output={"queries_generated": multi_queries, "intent": intent})


            with trace_span(trace, name="multi-query-vector-search", span_input=multi_queries) as span:
                import asyncio
                store = get_pgvector_store()
                category_filter = intent if intent not in ("general", "greeting", "out_of_scope") else None
                
                async def search_for_query(q_text: str):
                    emb = await generate_embedding(q_text)
                    return await store.hybrid_search(
                        db=db,
                        query=q_text,
                        query_embedding=emb,
                        top_k=settings.RETRIEVAL_TOP_K,
                        category=category_filter,
                    )

                # Search all queries concurrently
                search_tasks = [search_for_query(q) for q in multi_queries]
                search_results = await asyncio.gather(*search_tasks)
                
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
            with trace_span(trace, name="rerank", span_input=request.question) as span:
                from app.services.reranker import rerank
                if context_chunks:
                    context_chunks = rerank(
                        question=request.question,
                        candidates=context_chunks,
                        top_k=settings.RERANK_TOP_K,
                    )
                if span:
                    span.end(output={"reranked_count": len(context_chunks)})

            from app.services.llm_service import build_rag_prompt
            from app.services.memory import get_session_context, format_memory_for_prompt
            memory_ctx = await get_session_context(request.session_id or "")
            memory_context = format_memory_for_prompt(memory_ctx)
            prompt = build_rag_prompt(request.question, context_chunks, memory_context)
            
            # [OLLAMA — DISABLED] Originally: model=settings.OLLAMA_MODEL
            # [GROQ] Model used for streaming generation
            active_model = getattr(settings, "GROQ_MODEL", getattr(settings, "OLLAMA_MODEL", "qwen/qwen3.8-27b"))
            with trace_generation(trace, name="llm-generation", model=active_model, prompt=prompt) as gen:
                full_text = ""
                async for token in generate_response_stream(request.question, context_chunks, memory_context):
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
            clean_answer = parsed_stream.get("answer", full_text)
            parsed_conf = parsed_stream.get("confidence", 0.5)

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

            history = ChatHistory(
                session_id=request.session_id or str(uuid.uuid4()),
                question=request.question,
                answer=clean_answer[:2000],  # Store clean answer, not raw JSON
                intent=intent,
                # [OLLAMA — DISABLED] Originally: model_used=settings.OLLAMA_MODEL,
                # [GROQ] Record active Groq model
                model_used=active_model,
                confidence=calc_conf,
                citations=[{
                    "title": c.get("filename", "Unknown"),
                    "relevance_score": round(c.get("rerank_score", c.get("score", 0)), 3),
                    "source_type": c.get("source_type", ""),
                } for c in context_chunks],
                response_time_ms=elapsed,
            )
            db.add(history)
            await db.commit()

            yield "data: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/{chat_id}/feedback")
async def submit_feedback(
    chat_id: str,
    feedback: FeedbackRequest,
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

    await db.flush()

    # Trace to Langfuse
    trace_feedback(
        session_id=chat_id,  # session_id trace
        chat_id=actual_chat_id,
        rating=feedback.rating,
    )

    # Low-rating auto-improvement: flag for admin review
    suggestions_enabled = False
    if feedback.rating <= 2:
        logger.warning(
            f"LOW QUALITY RESPONSE flagged | session/chat={chat_id} | actual_chat_id={actual_chat_id} | "
            f"rating={feedback.rating} | category={feedback.category} | "
            f"solved={feedback.was_solved} | note='{feedback.feedback_text}'"
        )
        suggestions_enabled = True

    msg = "Thank you! Your feedback helps us improve MITS Copilot."
    if not is_helpful:
        msg = "Sorry this didn't help. We've logged this for review and will improve the answer."

    return FeedbackResponse(status="ok", message=msg, suggestions_enabled=suggestions_enabled)
