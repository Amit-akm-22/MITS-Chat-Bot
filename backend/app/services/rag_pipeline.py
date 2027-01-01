"""
RAG Pipeline Wrapper — delegates directly to the unified persistent LangGraph workflow
while preserving exact `process_chat(...)` return contract for `POST /api/chat/`
and `scripts/evaluate.py`.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import async_session
from app.models.schemas import ChatResponse, Citation
from app.services.fallback_store import fallback_store, is_db_connection_error
from app.services.graph import run_chat_pipeline
from app.services.memory import (
    ConversationAccessError,
    ConversationNotFoundError,
    resolve_or_create_conversation,
)

logger = logging.getLogger(__name__)


async def process_chat(
    question: str,
    session_id: Optional[str] = None,
    db: Optional[AsyncSession] = None,
    debug: bool = False,
    student_email: Optional[str] = None,
    student_name: Optional[str] = None,
    owner_id: Optional[str] = None,
    is_authenticated: bool = False,
    bypass_cache: bool = False,
    greeting_resolver: Optional[Callable[[str], Optional[str]]] = None,
    guest_token: Optional[str] = None,
    langfuse_trace: Any = None,
    db_available: bool = True,
) -> ChatResponse:
    """Process a chat question end-to-end through the unified LangGraph persistent StateGraph."""
    if db is None and db_available:
        async with async_session() as own_db:
            return await process_chat(
                question=question,
                session_id=session_id,
                db=own_db,
                debug=debug,
                student_email=student_email,
                student_name=student_name,
                owner_id=owner_id,
                is_authenticated=is_authenticated,
                bypass_cache=bypass_cache,
                greeting_resolver=greeting_resolver,
                guest_token=guest_token,
                langfuse_trace=langfuse_trace,
                db_available=True,
            )
    start_ms = time.time() * 1000.0
    resolved_owner = owner_id or (
        f"user:{student_email.strip().lower()}" if student_email else f"guest:{session_id or uuid.uuid4()}"
    )

    conv = None
    active_db = db if db_available else None
    if active_db is not None:
        try:
            conv, _ = await resolve_or_create_conversation(
                db=active_db,
                conversation_id=session_id,
                owner_id=resolved_owner,
                first_message=question,
                create_if_missing=True,
            )
        except (ConversationAccessError, ConversationNotFoundError):
            raise
        except Exception as e:
            if not is_db_connection_error(e):
                raise
            try:
                await active_db.rollback()
            except Exception:
                pass
            db_available = False
            active_db = None
            logger.warning(f"DB unavailable in process_chat ({e}); using fallback store")

    if conv is None:
        conv, _ = fallback_store.resolve_or_create_conversation(
            conversation_id=session_id,
            owner_id=resolved_owner,
            first_message=question,
            create_if_missing=True,
        )

    final_state = await run_chat_pipeline(
        question=question,
        conversation_id=conv.id,
        owner_id=resolved_owner,
        db=active_db,
        student_email=student_email,
        student_name=student_name,
        is_authenticated=is_authenticated,
        bypass_cache=bypass_cache,
        debug=debug,
        langfuse_trace=langfuse_trace,
        greeting_resolver=greeting_resolver,
        guest_token=guest_token,
        db_available=db_available,
    )

    total_ms = max(1, int(time.time() * 1000.0 - start_ms))
    raw_citations = final_state.get("citations") or []
    citation_models = [
        c if isinstance(c, Citation) else Citation(
            title=c.get("title", "MITS Knowledge Base"),
            url=c.get("url"),
            relevance_score=c.get("relevance_score"),
            chunk_id=c.get("chunk_id"),
            filename=c.get("filename"),
            chunk_text=c.get("chunk_text") or c.get("snippet", ""),
            category=c.get("category"),
            source_type=c.get("source_type"),
            trust_score=c.get("trust_score"),
            chunk_index=c.get("chunk_index"),
        )
        for c in raw_citations
    ]

    prompt_debug = None
    if debug:
        prompt_debug = {
            "full_prompt": final_state.get("internal_prompt"),
            "contextualized_question": final_state.get("contextualized_question"),
            "context_dependent": final_state.get("context_dependent"),
            "retrieved_chunks": [c.get("text", "") for c in (final_state.get("retrieved_chunks") or [])],
        }

    return ChatResponse(
        answer=final_state.get("answer") or "",
        citations=citation_models,
        session_id=conv.id,
        conversation_id=conv.id,
        guest_token=guest_token,
        chat_id=final_state.get("chat_history_id") or str(uuid.uuid4()),
        cached=bool(final_state.get("cached", False)),
        auth_url=final_state.get("auth_url"),
        response_time_ms=total_ms,
        confidence=float(final_state.get("confidence") or 0.0),
        model_used=final_state.get("model_used") or "",
        intent=final_state.get("intent") or "general",
        reasoning_chain=final_state.get("graph_results") or None,
        prompt_debug=prompt_debug,
    )
