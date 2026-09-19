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
) -> ChatResponse:
    """
    Process a chat question through the full pipeline.

    Flow:
    1. Check cache
    2. Check FAQ exact match
    3. Run LangGraph pipeline (classify → rewrite → retrieve → rerank → generate → validate)
    4. Cache result
    5. Trace to Langfuse

    Returns:
        ChatResponse with answer, citations, confidence, model_used
    """
    start_time = time.time()
    if not session_id:
        session_id = str(uuid.uuid4())

    # ── Step 1: Check cache ──────────────────────────────
    cached = await get_cached_response(question)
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
        question_clean = question.lower().strip()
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
            
            # NOTE: Removed the aggressive OR-based keyword matching because it was causing 
            # queries like 'mits deans' to match the generic 'What is MITS?' FAQ.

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
    expanded = expand_vague_query(question)
    retrieval_question = expanded if expanded != question else question

    with trace_stream(name="chat-pipeline", session_id=session_id, user_input={"question": question}) as trace:
        state = await run_chat_pipeline(retrieval_question, session_id, db)

        # Build response
        citations = [
            Citation(
                title=c.get("title", "Unknown"),
                url=c.get("url"),
                relevance_score=c.get("relevance_score", 0),
            )
            for c in state.get("citations", [])
        ]

        elapsed = int((time.time() - start_time) * 1000)

        response = ChatResponse(
            answer=state["answer"],
            citations=citations,
            session_id=session_id,
            response_time_ms=elapsed,
            confidence=state.get("confidence", 0.5),
            model_used=state.get("model_used", ""),
            intent=state.get("intent", "general"),
            reasoning_chain=state.get("reasoning_chain") or None,
            prompt_debug=state.get("prompt_debug") if debug else None,
        )

        if trace:
            trace.update(
                output=response.answer,
                metadata={
                    "intent": response.intent,
                    "model": response.model_used,
                    "confidence": response.confidence,
                    "latency_ms": elapsed,
                    "chunks_retrieved": len(state.get("context_chunks", [])),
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
