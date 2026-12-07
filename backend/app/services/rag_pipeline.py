"""
RAG Pipeline — rewired to use LangGraph orchestrator.

This is the main entry point for chat processing.
Delegates to the LangGraph pipeline (graph.py) for the full flow.
"""

import time
import uuid
import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.database import FAQEntry
from app.models.schemas import ChatResponse, Citation
from app.services.graph import run_chat_pipeline
from app.services.cache_service import get_cached_response, set_cached_response
from app.services.observability import trace_stream

logger = logging.getLogger(__name__)


async def process_chat(
    question: str,
    session_id: Optional[str] = None,
    db: Optional[AsyncSession] = None,
    debug: bool = False,
    student_email: Optional[str] = None,
) -> ChatResponse:
    """
    Process a chat question through the full pipeline.

    Flow:
    1. Check cache
    2. Check FAQ exact match
    3. Check MITS NbN Portal tool calling for personal student application data
    4. Run LangGraph pipeline (classify → rewrite → retrieve → rerank → generate → validate)
    5. Cache result
    6. Trace to Langfuse

    Returns:
        ChatResponse with answer, citations, confidence, model_used
    """
    start_time = time.time()
    if not session_id:
        session_id = str(uuid.uuid4())

    # ── Pre-NLP: Normalization, Spell Check & Interrogative Parsing ──
    from app.services.nlp_preprocessor import preprocess_query
    from app.services.nlp_postprocessor import postprocess_response
    from app.services.intent_router import classify_intent

    nlp_info = preprocess_query(question)
    clean_question = nlp_info["clean_query"]
    retrieval_enriched = nlp_info["retrieval_query"]
    intent_result = classify_intent(clean_question)

    # ── MITS NbN Portal Tool Calling for Personal Applications ─
    if intent_result.get("is_personal_nbn") and db:
        from app.services.chatbot_tools import execute_nbn_tool
        from app.services.llm_service import generate_nbn_response_stream, _clean_answer_text
        tool_name = intent_result.get("nbn_tool") or "get_application_history"
        tool_res = await execute_nbn_tool(
            tool_name=tool_name,
            chatbot_user_id=student_email,
            db=db,
            session_id=session_id,
            pending_query=question,
        )
        if tool_res.get("requires_auth"):
            return ChatResponse(
                answer="🔒 **Student Login Required**\n\nTo check your live application status on the MITS NbN Portal, please log in with your student account first using the **Student Sign In** button above.",
                citations=[],
                session_id=session_id,
                response_time_ms=int((time.time() - start_time) * 1000),
                confidence=1.0,
                model_used="nbn_auth",
                intent=intent_result.get("intent", "NO_DUES_STATUS"),
            )
        if tool_res.get("requires_nbn_link"):
            auth_url = tool_res.get("auth_url", "/api/auth/nbn/authorize")
            return ChatResponse(
                answer=(
                    "🔗 **Connect Your MITS NbN Account**\n\n"
                    "To view your personal application records (No-Dues, NOC, and Bonafide certificates), "
                    "please connect your chatbot account with your **MITS NbN Portal** account.\n\n"
                    f"👉 **[Connect MITS NbN Account]({auth_url})**"
                ),
                citations=[],
                session_id=session_id,
                response_time_ms=int((time.time() - start_time) * 1000),
                confidence=1.0,
                model_used="nbn_auth",
                intent=intent_result.get("intent", "NO_DUES_STATUS"),
            )
        if tool_res.get("error"):
            return ChatResponse(
                answer=f"⚠️ **MITS NbN Portal Notice:** {tool_res.get('error')}",
                citations=[],
                session_id=session_id,
                response_time_ms=int((time.time() - start_time) * 1000),
                confidence=0.5,
                model_used="nbn_api",
                intent=intent_result.get("intent", "NO_DUES_STATUS"),
            )
        
        full_text = ""
        async for token in generate_nbn_response_stream(
            question=clean_question,
            nbn_data=tool_res.get("data", {}),
        ):
            full_text += token

        return ChatResponse(
            answer=_clean_answer_text(full_text),
            citations=[Citation(title="MITS NbN Portal (Live API)", relevance_score=1.0)],
            session_id=session_id,
            response_time_ms=int((time.time() - start_time) * 1000),
            confidence=0.98,
            model_used="nbn_api",
            intent=intent_result.get("intent", "NO_DUES_STATUS"),
        )

    # ── Step 1: Check cache ──────────────────────────────
    cached = await get_cached_response(question) or await get_cached_response(clean_question)
    if cached:
        elapsed = int((time.time() - start_time) * 1000)
        return ChatResponse(
            answer=cached["answer"],
            citations=[Citation(**c) for c in cached.get("citations", [])],
            session_id=session_id,
            response_time_ms=elapsed,
            confidence=cached.get("confidence", 1.0),
            model_used=cached.get("model_used", "cache"),
            intent=cached.get("intent", ""),
        )

    # ── Step 2: Check FAQ — smarter 2-stage matching ────
    if db:
        question_clean = clean_question.lower().strip()
        keywords = [w for w in question_clean.split() if len(w) > 3]

        faq = None
        if keywords:
            # Stage 1: exact substring
            faq_result = await db.execute(
                select(FAQEntry)
                .where(FAQEntry.question.ilike(f"%{question_clean}%"))
                .where(FAQEntry.is_active == True)
                .order_by(FAQEntry.priority.desc())
                .limit(1)
            )
            faq = faq_result.scalar_one_or_none()

        if faq:
            elapsed = int((time.time() - start_time) * 1000)
            return ChatResponse(
                answer=faq.answer,
                citations=[Citation(title="MITS FAQ Database", relevance_score=1.0)],
                session_id=session_id,
                response_time_ms=elapsed,
                confidence=1.0,
                model_used="faq",
                intent=faq.category or "faq",
            )

    # ── Step 3: Run LangGraph pipeline with Observability ─
    # Expand vague queries before the pipeline for better retrieval
    from app.api.chat import expand_vague_query
    expanded = expand_vague_query(clean_question)
    retrieval_question = retrieval_enriched if retrieval_enriched else (expanded if expanded != clean_question else clean_question)

    with trace_stream(name="chat-pipeline", session_id=session_id, user_input={"question": question, "clean_question": clean_question}) as trace:
        # Inject the trace into state so graph nodes (generate_node) can attach nested spans
        state = await run_chat_pipeline(retrieval_question, session_id, db, langfuse_trace=trace)

        # ── Post-NLP: Response sanitization and fallback enrichment ──
        post_result = postprocess_response(
            answer=state["answer"],
            intent=state.get("intent", "general"),
            confidence=state.get("confidence", 0.5),
            query_info=nlp_info,
        )
        final_answer = post_result["clean_answer"]

        # Build response
        citations = [
            Citation(
                title=c.get("title", "Unknown"),
                filename=c.get("filename") or c.get("title", "Unknown"),
                url=c.get("url"),
                relevance_score=c.get("relevance_score", 0),
                chunk_id=c.get("chunk_id") or c.get("id"),
                chunk_index=c.get("chunk_index"),
                chunk_text=c.get("chunk_text") or c.get("text"),
                category=c.get("category"),
                source_type=c.get("source_type"),
                trust_score=c.get("trust_score"),
            )
            for c in state.get("citations", [])
        ]

        elapsed = int((time.time() - start_time) * 1000)

        response = ChatResponse(
            answer=final_answer,
            citations=citations,
            session_id=session_id,
            response_time_ms=elapsed,
            confidence=state.get("confidence", 0.5),
            model_used=state.get("model_used", ""),
            intent=state.get("intent", "general"),
            reasoning_chain=state.get("reasoning_chain") or None,
            prompt_debug=state.get("prompt_debug") if debug else None,
        )

        # Update root trace with final output and key metadata
        if trace:
            trace.update(
                output=response.answer,
                metadata={
                    "intent":            response.intent,
                    "model":             response.model_used,
                    "confidence":        response.confidence,
                    "latency_ms":        elapsed,
                    "chunks_retrieved":  len(state.get("context_chunks", [])),
                }
            )
            top_score = state["context_chunks"][0].get("rerank_score", 0) if state.get("context_chunks") else 0
            if top_score > 0:
                trace.score(name="rerank_top_score", value=top_score)


    # ── Step 4: Cache result (only for high-confidence answers) ─
    # Don't cache fallback answers or low-confidence responses.
    # Cache under the ORIGINAL question — that's the key get_cached_response reads
    # on the next request. Caching under the expanded `retrieval_question` would
    # make repeat queries miss the L1/L2 cache entirely.
    if response.confidence >= 0.5 and response.model_used not in ("fallback", ""):
        await set_cached_response(question, {
            "answer": response.answer,
            "citations": [c.model_dump() for c in citations],
            "confidence": response.confidence,
            "model_used": response.model_used,
            "intent": response.intent,
        })

    return response
