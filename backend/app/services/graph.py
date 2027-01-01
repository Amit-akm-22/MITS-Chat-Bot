"""
Unified Persistent LangGraph Orchestration for MITS AI Copilot.

Powers BOTH `POST /api/chat/stream` (SSE streaming via LangGraph StreamWriter) and
`POST /api/chat/` (JSON response + offline RAGAS evaluation), backed by a genuine
PostgreSQL checkpointer (`AsyncPostgresSaver`) using a shared connection pool.

Execution order per turn:
  load_context -> contextualize -> route_and_cache ->
    [fast_response | nbn_tool | (retrieve -> generate -> validate)] -> persist_turn
"""

from __future__ import annotations

import hashlib
import logging
import math
import time
from dataclasses import dataclass
from typing import Annotated, Any, Callable, Dict, List, Optional, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import StreamWriter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.content_filter import add_hallucination_guard, check_input_safety
from app.models.database import FAQEntry, async_session
from app.services.cache_service import (
    NON_CACHEABLE_INTENTS,
    get_cached_response,
    set_cached_response,
)
from app.services.embeddings import generate_embedding, generate_embeddings_batch
from app.services.graph_retriever import (
    expand_query_with_graph,
    retrieve_relationship_context,
)
from app.services.intent_router import classify_intent
from app.services.llm_service import (
    _clean_answer_text,
    _parse_structured_output,
    _validate_no_hallucination,
    build_rag_prompt,
    generate_nbn_response_stream,
    generate_response,
    generate_response_stream,
    needs_escalation,
)
from app.services.memory import (
    assemble_budgeted_memory_context,
    extract_and_store_long_term_memories,
    load_conversation_context,
    maybe_update_summary,
    persist_turn,
    resolve_or_create_conversation,
)
from app.services.fallback_store import (
    can_resolve_db_host,
    fallback_store,
    is_db_connection_error,
    search_seed_knowledge,
)
from app.services.nlp_postprocessor import postprocess_response
from app.services.nlp_preprocessor import preprocess_query
from app.services.observability import trace_generation, trace_span
from app.services.pgvector_store import get_pgvector_store
from app.services.query_rewriter import (
    contextualize_question,
    generate_multi_queries_local,
    rewrite_query,
)
from app.services.reranker import rerank

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Runtime Dependency Container (not checkpointed by ormsgpack) ───────────────


@dataclass
class GraphRuntime:
    db: Optional[AsyncSession] = None
    langfuse_trace: Any = None
    greeting_resolver: Optional[Callable[[str], Optional[str]]] = None
    stream_tokens: bool = False
    guest_token: Optional[str] = None
    owns_db_session: bool = False
    auto_commit: bool = True
    db_available: bool = True


# ── Checkpointer & Compiled Graph Lifecycle ───────────────────────────────────

_checkpointer: Any = None
_compiled_graph: Any = None
_owned_pool: Any = None
_workflow_builder: Optional[StateGraph] = None


def set_graph_checkpointer(checkpointer: Any) -> None:
    """Attach the shared FastAPI lifespan checkpointer and recompile the StateGraph."""
    global _checkpointer, _compiled_graph
    _checkpointer = checkpointer
    _compiled_graph = None
    if _workflow_builder is not None:
        _compiled_graph = _workflow_builder.compile(checkpointer=_checkpointer)


def get_graph_checkpointer() -> Any:
    return _checkpointer


async def close_graph_checkpointer() -> None:
    """Close lazy standalone checkpointer pool if created outside FastAPI lifespan."""
    global _owned_pool, _checkpointer, _compiled_graph
    if _owned_pool is not None:
        try:
            await _owned_pool.close()
        except Exception as e:
            logger.debug(f"Checkpointer pool close warning: {e}")
        _owned_pool = None
        _checkpointer = None
        _compiled_graph = None


async def ensure_compiled_graph():
    """Return compiled persistent StateGraph, lazily initializing AsyncPostgresSaver if needed."""
    global _checkpointer, _compiled_graph, _owned_pool
    if _compiled_graph is not None:
        return _compiled_graph

    builder = _build_workflow()
    if _checkpointer is None:
        pool = None
        try:
            import asyncio
            if not await can_resolve_db_host(settings.postgres_psycopg_dsn):
                raise OSError("PostgreSQL hostname could not be resolved via DNS")
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import AsyncConnectionPool

            pool = AsyncConnectionPool(
                conninfo=settings.postgres_psycopg_dsn,
                min_size=1,
                max_size=6,
                open=False,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            )
            await asyncio.wait_for(pool.open(), timeout=5.0)
            saver = AsyncPostgresSaver(pool)
            await asyncio.wait_for(saver.setup(), timeout=5.0)
            _owned_pool = pool
            _checkpointer = saver
            logger.info("✅ Initialized AsyncPostgresSaver checkpointer for LangGraph workflow")
        except Exception as e:
            if pool is not None:
                try:
                    await pool.close()
                except Exception:
                    pass
            logger.warning(f"⚠️ PostgreSQL checkpointer unavailable, falling back to MemorySaver: {e}")
            from langgraph.checkpoint.memory import MemorySaver

            _checkpointer = MemorySaver()

    _compiled_graph = builder.compile(checkpointer=_checkpointer)
    return _compiled_graph


# ── LangGraph State Schema ────────────────────────────────────────────────────


class ChatGraphState(TypedDict):
    # Persistent message ledger maintained via LangGraph `add_messages` reducer
    messages: Annotated[list[AnyMessage], add_messages]

    # Request metadata
    conversation_id: str
    owner_id: str
    student_email: Optional[str]
    student_name: Optional[str]
    original_question: str
    clean_question: str
    nlp_info: dict
    is_authenticated: bool
    bypass_cache: bool
    debug: bool

    # Memory & Contextualization
    conversation_title: str
    summary: str
    recent_history: list[dict]
    long_term_memories: list[dict]
    memory_cache_hit: bool
    memory_latency_ms: int
    checkpoint_latency_ms: int

    contextualized_question: str
    context_dependent: bool
    needs_clarification: bool
    clarification_message: Optional[str]
    rewrite_method: str

    # Intent & Routing
    intent: str
    department: Optional[str]
    entities_mentioned: list[str]
    route: str  # fast_response | nbn_tool | rag
    nbn_tool_name: Optional[str]
    nbn_is_mixed: bool
    is_personal: bool

    # Retrieval & Generation Outputs
    retrieved_chunks: list[dict]
    graph_results: list[dict]
    answer: str
    citations: list[dict]
    model_used: str
    confidence: float
    cached: bool
    auth_url: Optional[str]
    internal_prompt: Optional[str]
    hallucination_passed: bool
    retrieval_time_ms: int
    chat_history_id: Optional[str]
    summary_updated: bool
    memories_extracted: int
    start_time_ms: float


def _hash_owner_for_trace(owner_id: Optional[str]) -> str:
    if not owner_id:
        return "anonymous"
    return hashlib.sha256(owner_id.encode()).hexdigest()[:12]


def _get_runtime(config: RunnableConfig) -> GraphRuntime:
    rt = (config or {}).get("configurable", {}).get("runtime")
    if isinstance(rt, GraphRuntime):
        return rt
    return GraphRuntime()


def _hydrate_history_from_checkpoint(state_messages: List[AnyMessage]) -> List[Dict[str, Any]]:
    """Convert checkpointed LangGraph messages (excluding current turn) into standard dicts."""
    if not state_messages or len(state_messages) <= 1:
        return []
    out: List[Dict[str, Any]] = []
    for msg in state_messages[:-1]:
        role = "user" if isinstance(msg, HumanMessage) else "assistant"
        content = str(msg.content) if msg.content else ""
        if content:
            out.append({"role": role, "content": content})
    return out[-settings.MEMORY_SHORT_TERM_LIMIT :]


def _compute_confidence(chunks: List[Dict[str, Any]]) -> float:
    if not chunks:
        return 0.0
    top = chunks[0]
    if "rerank_score" in top:
        raw = float(top["rerank_score"])
        return round(1.0 / (1.0 + math.exp(-raw)), 3)
    return round(float(top.get("score", 0.5)), 3)


def _format_citations(chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen_titles = set()
    citations: List[Dict[str, Any]] = []
    for chunk in chunks[:6]:
        title = chunk.get("filename") or chunk.get("title") or "MITS Knowledge Base"
        url = chunk.get("source_url") or chunk.get("url") or None
        key = (title, url)
        if key in seen_titles:
            continue
        seen_titles.add(key)
        score = float(chunk.get("rerank_score", chunk.get("score", 0.0)))
        if "rerank_score" in chunk:
            score = 1.0 / (1.0 + math.exp(-score))
        citations.append(
            {
                "id": chunk.get("id") or chunk.get("chunk_id") or "",
                "title": title,
                "url": url,
                "relevance_score": round(score, 3),
                "chunk_id": chunk.get("chunk_id") or chunk.get("id"),
                "filename": chunk.get("filename"),
                "chunk_text": (chunk.get("text") or "")[:300],
                "category": chunk.get("category"),
                "source_type": chunk.get("source_type"),
                "trust_score": chunk.get("trust_score"),
                "chunk_index": chunk.get("chunk_index"),
            }
        )
    return citations


# ── Graph Nodes ───────────────────────────────────────────────────────────────


async def load_context_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Load owned conversation state, PostgreSQL/Redis short-term history, summary & user memories."""
    rt = _get_runtime(config)
    db = rt.db if rt.db_available else None

    writer({"type": "status", "step": "memory", "message": "Restoring conversation context..."})
    t0 = time.perf_counter()

    conv = None
    ctx: Dict[str, Any] = {"summary": "", "recent_messages": [], "cache_hit": False}
    long_term_memories: List[Dict[str, Any]] = []

    if db is not None:
        try:
            conv, _ = await resolve_or_create_conversation(
                db=db,
                conversation_id=state["conversation_id"],
                owner_id=state["owner_id"],
                first_message=state["original_question"],
                create_if_missing=True,
            )

            with trace_span(
                rt.langfuse_trace,
                "load_conversation_memory",
                {"conversation_id": conv.id, "owner_hash": _hash_owner_for_trace(state["owner_id"])},
            ):
                ctx = await load_conversation_context(
                    db=db,
                    conversation_id=conv.id,
                    owner_id=state["owner_id"],
                    recent_limit=settings.MEMORY_SHORT_TERM_LIMIT,
                )
                long_term_memories = await retrieve_long_term_memories_safe(
                    db=db,
                    owner_id=state["owner_id"],
                    query=state["clean_question"],
                )
        except Exception as e:
            if not is_db_connection_error(e):
                raise
            try:
                await db.rollback()
            except Exception:
                pass
            rt.db = None
            rt.db_available = False
            db = None
            logger.warning(f"⚠️ DB unavailable in load_context_node ({e}); activating in-memory fallback")

    if db is None:
        conv, _ = fallback_store.resolve_or_create_conversation(
            conversation_id=state["conversation_id"],
            owner_id=state["owner_id"],
            first_message=state["original_question"],
            create_if_missing=True,
        )
        ctx = fallback_store.load_context(
            conversation_id=conv.id,
            owner_id=state["owner_id"],
            recent_limit=settings.MEMORY_SHORT_TERM_LIMIT,
        )

    recent_history = list(ctx.get("recent_messages") or [])
    if not recent_history and len(state.get("messages") or []) > 1:
        recent_history = _hydrate_history_from_checkpoint(state["messages"])

    mem_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "conversation_id": conv.id,
        "conversation_title": conv.title,
        "summary": ctx.get("summary") or "",
        "recent_history": recent_history,
        "long_term_memories": long_term_memories,
        "memory_cache_hit": bool(ctx.get("cache_hit", False)),
        "memory_latency_ms": mem_ms,
    }


async def retrieve_long_term_memories_safe(db: AsyncSession, owner_id: str, query: str) -> List[Dict[str, Any]]:
    from app.services.memory import retrieve_long_term_memories

    try:
        return await retrieve_long_term_memories(db=db, owner_id=owner_id, query=query)
    except Exception as e:
        logger.debug(f"Long-term memory retrieval skipped safely: {e}")
        return []


async def contextualize_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Resolve coreferences & ambiguous follow-ups BEFORE cache lookup, intent routing, and retrieval."""
    rt = _get_runtime(config)
    writer({"type": "status", "step": "contextualize", "message": "Understanding question in context..."})

    with trace_span(
        rt.langfuse_trace,
        "contextualize_query",
        {
            "conversation_id": state["conversation_id"],
            "history_turns": len(state.get("recent_history") or []),
            "has_summary": bool(state.get("summary")),
        },
    ):
        ctx_res = await contextualize_question(
            question=state["clean_question"],
            recent_messages=state.get("recent_history") or [],
            summary=state.get("summary") or "",
            user_memories=state.get("long_term_memories") or [],
        )

    return {
        "contextualized_question": ctx_res["contextualized_question"],
        "context_dependent": bool(ctx_res["context_dependent"]),
        "needs_clarification": bool(ctx_res["needs_clarification"]),
        "clarification_message": ctx_res.get("clarification_message"),
        "rewrite_method": ctx_res.get("method", "unknown"),
    }


async def route_and_cache_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Classify intent on contextualized query, enforce safety & NbN routing, and check safe cache."""
    rt = _get_runtime(config)
    db = rt.db if rt.db_available else None
    orig_q = state["original_question"]
    ctx_q = state["contextualized_question"]
    context_dep = bool(state.get("context_dependent", False))

    # 1. Ambiguous follow-up requiring user clarification
    if state.get("needs_clarification"):
        return {
            "route": "fast_response",
            "intent": "clarification",
            "is_personal": True,
            "answer": state.get("clarification_message")
            or "Could you please clarify who or which topic you are asking about?",
            "citations": [],
            "model_used": "clarification-guard",
            "confidence": 1.0,
            "cached": False,
        }

    # 2. Prompt injection check
    is_safe, unsafe_reason = check_input_safety(orig_q)
    if not is_safe:
        return {
            "route": "fast_response",
            "intent": "safety_blocked",
            "is_personal": True,
            "answer": f"I cannot process that request because it violates security policy ({unsafe_reason}).",
            "citations": [],
            "model_used": "safety-guard",
            "confidence": 1.0,
            "cached": False,
        }

    # 3. Greeting / generic fast path ONLY when NOT a follow-up question
    if not context_dep and rt.greeting_resolver is not None:
        greeting_ans = rt.greeting_resolver(state["clean_question"]) or rt.greeting_resolver(orig_q)
        if greeting_ans:
            return {
                "route": "fast_response",
                "intent": "greeting",
                "is_personal": False,
                "answer": greeting_ans,
                "citations": [],
                "model_used": "greeting-fastpath",
                "confidence": 1.0,
                "cached": False,
            }

    # 4. Intent classification strictly using contextualized standalone query
    intent_res = classify_intent(ctx_q)
    intent = intent_res.get("intent", "general")
    department = intent_res.get("department")
    entities = list(intent_res.get("entities") or [])
    is_nbn_personal = bool(
        intent_res.get("is_personal_nbn")
        or intent_res.get("is_nbn_personal")
        or intent_res.get("nbn_tool")
    )

    # 5. Out-of-scope check
    if intent == "out_of_scope":
        return {
            "route": "fast_response",
            "intent": "out_of_scope",
            "department": department,
            "entities_mentioned": entities,
            "is_personal": False,
            "answer": (
                "I'm the MITS Gwalior AI Copilot, designed to help with questions about "
                "Madhav Institute of Technology and Science (admissions, departments, fees, hostels, faculty, "
                "and student portals like One-Desk/NbN). Could you rephrase your question around MITS Gwalior?"
            ),
            "citations": [],
            "model_used": "intent-guard",
            "confidence": 0.95,
            "cached": False,
        }

    # 6. Personal MITS NbN Portal workflow
    if is_nbn_personal:
        return {
            "route": "nbn_tool",
            "intent": intent or "nbn_status",
            "department": department,
            "entities_mentioned": entities,
            "nbn_tool_name": intent_res.get("nbn_tool") or "get_application_history",
            "nbn_is_mixed": bool(intent_res.get("is_mixed", False)),
            "is_personal": True,
        }

    # 7. Safe Global Semantic Cache (NEVER consulted for context-dependent or personal queries!)
    if not state.get("bypass_cache") and not context_dep and intent not in NON_CACHEABLE_INTENTS:
        cached = await get_cached_response(
            ctx_q,
            context_dependent=context_dep,
            is_personal=False,
            cache_key_query=ctx_q,
        )
        if cached:
            return {
                "route": "fast_response",
                "intent": cached.get("intent", intent),
                "department": department,
                "entities_mentioned": entities,
                "is_personal": False,
                "answer": cached.get("answer", ""),
                "citations": cached.get("citations", []),
                "model_used": cached.get("model", "semantic-cache"),
                "confidence": float(cached.get("confidence", 0.9)),
                "cached": True,
            }

    # 8. Curated FAQ match
    if db is not None and not context_dep and len(ctx_q.strip()) >= 6:
        try:
            q_clean = ctx_q.strip().lower()
            faq_res = await db.execute(
                select(FAQEntry)
                .where(FAQEntry.is_active.is_(True))
                .where(
                    (func.lower(FAQEntry.question) == q_clean)
                    | FAQEntry.question.ilike(f"%{q_clean}%")
                )
                .order_by(FAQEntry.priority.desc())
                .limit(1)
            )
            faq = faq_res.scalar_one_or_none()
            if faq is not None:
                return {
                    "route": "fast_response",
                    "intent": "faq",
                    "department": department,
                    "entities_mentioned": entities,
                    "is_personal": False,
                    "answer": faq.answer,
                    "citations": [
                        {
                            "title": "MITS FAQ Database",
                            "url": None,
                            "snippet": faq.question[:150],
                            "relevance_score": 1.0,
                        }
                    ],
                    "model_used": "curated-faq",
                    "confidence": 0.98,
                    "cached": False,
                }
        except Exception as e:
            if is_db_connection_error(e):
                try:
                    await db.rollback()
                except Exception:
                    pass
                rt.db = None
                rt.db_available = False
            logger.debug(f"FAQ check skipped: {e}")

    # 9. Full Hybrid RAG Pipeline
    return {
        "route": "rag",
        "intent": intent,
        "department": department,
        "entities_mentioned": entities,
        "is_personal": False,
    }


def _branch_after_routing(state: ChatGraphState) -> str:
    return state.get("route") or "rag"


async def fast_response_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Emit fast-path response (clarification, greeting, semantic cache, FAQ, safety)."""
    rt = _get_runtime(config)
    answer = state.get("answer") or ""
    if rt.stream_tokens and answer:
        writer({"type": "token", "content": answer})
    return {
        "answer": answer,
        "hallucination_passed": True,
        "messages": [AIMessage(content=answer)],
    }


async def nbn_tool_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Execute authenticated MITS NbN Portal tool with third-party privacy enforcement."""
    from app.services.chatbot_tools import execute_nbn_tool

    rt = _get_runtime(config)
    db = rt.db if rt.db_available else None
    writer({"type": "status", "step": "nbn_portal", "message": "Checking MITS NbN Portal records..."})

    # Match existing NbN identity keying cleanly (authenticated student email only)
    chatbot_user_id = state.get("student_email")
    tool_name = state.get("nbn_tool_name") or "get_application_history"

    tool_res = await execute_nbn_tool(
        tool_name=tool_name,
        chatbot_user_id=chatbot_user_id,
        db=db,
        session_id=state["conversation_id"],
        pending_query=state["contextualized_question"],
        student_name=state.get("student_name"),
    )

    if tool_res.get("access_denied"):
        msg = tool_res.get(
            "message",
            "🔒 **Access Denied**\n\nYou do not have access to view another student's application status.",
        )
        if rt.stream_tokens:
            writer({"type": "token", "content": msg})
        return {
            "answer": msg,
            "intent": "nbn_privacy_blocked",
            "citations": [],
            "confidence": 1.0,
            "model_used": "nbn_auth_guard",
            "hallucination_passed": True,
            "messages": [AIMessage(content=msg)],
        }

    if tool_res.get("requires_auth"):
        msg = (
            "🔒 **Student Login Required**\n\n"
            "To check your live application status on the MITS NbN Portal, please log in with your "
            "student account first using the **Student Sign In** button above."
        )
        if rt.stream_tokens:
            writer({"type": "token", "content": msg})
        return {
            "answer": msg,
            "intent": "nbn_auth_required",
            "citations": [],
            "confidence": 1.0,
            "model_used": "nbn_auth_guard",
            "hallucination_passed": True,
            "messages": [AIMessage(content=msg)],
        }

    if tool_res.get("requires_nbn_link"):
        auth_url = tool_res.get("auth_url", "/api/auth/nbn/authorize")
        msg = (
            "🔗 **Connect Your MITS NbN Account**\n\n"
            "To view your personal application records (No-Dues, NOC, and Bonafide certificates), "
            "please connect your chatbot account with your **MITS NbN Portal** account.\n\n"
            f"👉 **[Connect MITS NbN Account]({auth_url})**\n\n"
            "*(Account linking happens once. After clicking Allow, your application status will be accessible directly in chat.)*"
        )
        if rt.stream_tokens:
            writer({"type": "token", "content": msg})
        return {
            "answer": msg,
            "intent": "nbn_auth_required",
            "auth_url": auth_url,
            "citations": [],
            "confidence": 1.0,
            "model_used": "nbn_oauth",
            "hallucination_passed": True,
            "messages": [AIMessage(content=msg)],
        }

    if tool_res.get("error"):
        err_msg = (
            f"⚠️ **MITS NbN Portal Notice**\n\n"
            f"{tool_res.get('error')}\n\n"
            f"You can also check your applications directly on the [MITS NbN Portal]({settings.NBN_BASE_URL})."
        )
        if rt.stream_tokens:
            writer({"type": "token", "content": err_msg})
        return {
            "answer": err_msg,
            "intent": "nbn_status",
            "citations": [],
            "confidence": 0.4,
            "model_used": "nbn-error-fallback",
            "hallucination_passed": True,
            "messages": [AIMessage(content=err_msg)],
        }

    nbn_data = tool_res.get("data", {})
    budgeted_mem = assemble_budgeted_memory_context(
        question=state["original_question"],
        context_chunks=[],
        summary=state.get("summary") or "",
        recent_messages=state.get("recent_history") or [],
        long_term_memories=state.get("long_term_memories") or [],
    )

    context_chunks: List[Dict[str, Any]] = []
    if state.get("nbn_is_mixed"):
        if db is not None:
            try:
                store = get_pgvector_store()
                emb = None
                try:
                    emb = await generate_embedding(state["contextualized_question"])
                except Exception:
                    emb = None
                context_chunks = await store.hybrid_search(
                    db=db,
                    query=state["contextualized_question"],
                    query_embedding=emb,
                    top_k=4,
                    category="noc",
                )
            except Exception as e:
                if is_db_connection_error(e):
                    try:
                        await db.rollback()
                    except Exception:
                        pass
                    rt.db = None
                    rt.db_available = False
                logger.warning(f"Could not retrieve RAG chunks for mixed NbN query: {e}")
        if not context_chunks:
            context_chunks = search_seed_knowledge(state["contextualized_question"], top_k=4)

    tokens: List[str] = []
    async for tok in generate_nbn_response_stream(
        question=state["contextualized_question"],
        nbn_data=nbn_data,
        context_chunks=context_chunks if context_chunks else None,
        memory_context=budgeted_mem,
        owner_name=tool_res.get("owner_name") or state.get("student_name"),
    ):
        tokens.append(tok)
        if rt.stream_tokens:
            writer({"type": "token", "content": tok})

    answer = _clean_answer_text("".join(tokens))
    return {
        "answer": answer,
        "intent": "nbn_status",
        "citations": [
            {
                "id": "nbn-api",
                "title": "MITS NbN Portal (Live API)",
                "url": settings.NBN_BASE_URL,
                "filename": "MITS NbN Live Application Records",
                "chunk_text": "Verified real-time personal student application status.",
                "source_type": "nbn_api",
                "trust_score": 1.0,
                "relevance_score": 1.0,
            }
        ],
        "confidence": 0.98,
        "model_used": f"groq-{settings.GROQ_MODEL}-nbn",
        "hallucination_passed": True,
        "messages": [AIMessage(content=answer)],
    }


async def retrieve_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Run hybrid retrieval (KG + multi-query PGVector + BM25 + RRF + Cross-Encoder) using contextualized query."""
    rt = _get_runtime(config)
    db = rt.db
    ctx_q = state["contextualized_question"]
    intent = state.get("intent", "general")

    writer({"type": "status", "step": "retrieving", "message": "Searching MITS knowledge base..."})
    t0 = time.perf_counter()

    with trace_span(rt.langfuse_trace, "hybrid_rag_retrieval", {"query": ctx_q, "intent": intent}):
        # 1. Domain query rewrite + multi-query generation
        try:
            rewritten = await rewrite_query(ctx_q, intent)
        except Exception:
            rewritten = ctx_q

        queries = list(dict.fromkeys([ctx_q, rewritten] + generate_multi_queries_local(rewritten)))[:4]

        # 2. Knowledge Graph expansion (requires PostgreSQL)
        graph_results: List[Dict[str, Any]] = []
        active_db = rt.db if rt.db_available else None
        if settings.GRAPH_RETRIEVAL_ENABLED and active_db is not None:
            try:
                expanded_terms = await expand_query_with_graph(active_db, ctx_q)
                if expanded_terms:
                    queries.append(f"{ctx_q} {' '.join(expanded_terms[:3])}")
                graph_results = await retrieve_relationship_context(active_db, ctx_q, top_k=5)
            except Exception as e:
                if is_db_connection_error(e):
                    try:
                        await active_db.rollback()
                    except Exception:
                        pass
                    rt.db = None
                    rt.db_available = False
                    active_db = None
                logger.debug(f"Knowledge Graph expansion skipped safely: {e}")

        # 3. Embeddings batch (with resilient single-embedding fallback)
        try:
            emb_array = await generate_embeddings_batch(queries)
            embeddings_list = [emb.tolist() for emb in emb_array]
        except Exception:
            embeddings_list = []
            for q_item in queries[:2]:
                try:
                    embeddings_list.append(await generate_embedding(q_item))
                except Exception:
                    pass

        # 4. PGVector + BM25 Hybrid Search + RRF merge (continues cleanly via bundled seed corpus if DB unreachable/unseeded)
        all_candidates: List[Dict[str, Any]] = []
        seen_chunk_keys = set()
        if active_db is not None:
            store = get_pgvector_store()
            active_queries = queries if embeddings_list else queries[:2]
            for idx, q_item in enumerate(active_queries):
                emb = embeddings_list[idx] if idx < len(embeddings_list) else None
                try:
                    hits = await store.hybrid_search(
                        db=active_db,
                        query=q_item,
                        query_embedding=emb,
                        top_k=settings.RETRIEVAL_TOP_K,
                        graph_results=graph_results if idx == 0 else None,
                    )
                    for h in hits:
                        key = h.get("chunk_id") or h.get("id") or (h.get("text") or "")[:120]
                        if key not in seen_chunk_keys:
                            seen_chunk_keys.add(key)
                            all_candidates.append(h)
                except Exception as e:
                    if is_db_connection_error(e):
                        try:
                            await active_db.rollback()
                        except Exception:
                            pass
                        rt.db = None
                        rt.db_available = False
                        active_db = None
                        logger.warning(f"Hybrid search DB failure ({e}); switching to bundled seed knowledge fallback")
                        break
                    logger.warning(f"Hybrid search failed for sub-query '{q_item[:50]}': {e}")

        if not all_candidates:
            for q_item in queries[:2]:
                for h in search_seed_knowledge(q_item, top_k=settings.RETRIEVAL_TOP_K):
                    key = h.get("chunk_id") or h.get("id")
                    if key not in seen_chunk_keys:
                        seen_chunk_keys.add(key)
                        all_candidates.append(h)

        # 5. Rerank (Cross-Encoder locally, lightweight lexical/RRF fallback on low-RAM Render)
        if all_candidates:
            import asyncio
            reranked = await asyncio.to_thread(
                rerank,
                question=ctx_q,
                candidates=all_candidates,
                top_k=settings.RERANK_TOP_K,
            )
        else:
            reranked = []

    retrieval_ms = int((time.perf_counter() - t0) * 1000)
    confidence = _compute_confidence(reranked)
    citations = _format_citations(reranked)

    return {
        "retrieved_chunks": reranked,
        "graph_results": graph_results,
        "citations": citations,
        "confidence": confidence,
        "retrieval_time_ms": retrieval_ms,
    }


async def generate_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Assemble token-budgeted 3-layer memory + RAG context and generate/stream LLM answer."""
    rt = _get_runtime(config)
    chunks = state.get("retrieved_chunks") or []
    orig_q = state["original_question"]
    ctx_q = state["contextualized_question"]
    context_dep = bool(state.get("context_dependent", False))

    budgeted_mem = assemble_budgeted_memory_context(
        question=orig_q,
        context_chunks=chunks,
        summary=state.get("summary") or "",
        recent_messages=state.get("recent_history") or [],
        long_term_memories=state.get("long_term_memories") or [],
    )

    prompt_q = (
        f"{orig_q}\n[Contextualized standalone question: {ctx_q}]"
        if context_dep and ctx_q and ctx_q.lower() != orig_q.lower()
        else orig_q
    )

    internal_prompt = (
        build_rag_prompt(prompt_q, chunks, budgeted_mem) if state.get("debug") else None
    )

    writer({"type": "status", "step": "generating", "message": "Generating answer..."})

    with trace_generation(
        rt.langfuse_trace,
        name="rag_generation",
        model=settings.GROQ_MODEL,
        prompt=prompt_q,
    ):
        if rt.stream_tokens:
            raw_tokens: List[str] = []
            async for tok in generate_response_stream(
                question=prompt_q,
                context_chunks=chunks,
                memory_context=budgeted_mem,
            ):
                raw_tokens.append(tok)
                writer({"type": "token", "content": tok})
            full_raw = "".join(raw_tokens)
            parsed = _parse_structured_output(full_raw)
            raw_ans = parsed.get("answer") or _clean_answer_text(full_raw)
            parsed_conf = float(parsed.get("confidence", state.get("confidence") or 0.5))
            post_res = postprocess_response(
                raw_ans, state.get("intent", "general"), parsed_conf, state.get("nlp_info") or {}
            )
            answer = post_res["clean_answer"]
            if chunks:
                top_trust = float(chunks[0].get("trust_score", 0.5))
                trust_floor = 0.90 if top_trust >= 0.99 else (0.75 if top_trust >= 0.7 else 0.55)
                parsed_conf = max(parsed_conf, trust_floor)
            model_used = f"groq-{settings.GROQ_MODEL}"
            return {
                "answer": answer,
                "confidence": round(min(1.0, parsed_conf), 3),
                "model_used": model_used,
                "internal_prompt": internal_prompt,
            }
        else:
            escalate = needs_escalation(ctx_q, chunks)
            gen_res = await generate_response(
                question=prompt_q,
                context_chunks=chunks,
                memory_context=budgeted_mem,
                use_escalation=escalate,
                langfuse_trace=rt.langfuse_trace,
            )
            raw_ans = _clean_answer_text(gen_res.get("answer") or "")
            conf_val = float(gen_res.get("confidence", state.get("confidence") or 0.5))
            post_res = postprocess_response(
                raw_ans, state.get("intent", "general"), conf_val, state.get("nlp_info") or {}
            )
            answer = post_res["clean_answer"]
            model_used = gen_res.get("model") or f"groq-{settings.GROQ_MODEL}"
            return {
                "answer": answer,
                "confidence": round(min(1.0, conf_val), 3),
                "model_used": model_used,
                "internal_prompt": internal_prompt,
            }


async def validate_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Validate response groundedness and commit AIMessage to LangGraph checkpoint state."""
    answer = state.get("answer") or ""
    chunks = state.get("retrieved_chunks") or []
    confidence = float(state.get("confidence") or 0.0)

    is_grounded = True
    try:
        is_grounded = bool(_validate_no_hallucination(answer, chunks))
    except Exception:
        is_grounded = True

    guarded = add_hallucination_guard(answer, confidence, bool(chunks))
    if not guarded:
        guarded = "I could not find enough verified MITS information to answer that confidently."

    # Only stream extra guard suffix if added post-stream
    rt = _get_runtime(config)
    if rt.stream_tokens and len(guarded) > len(answer) and guarded.startswith(answer):
        suffix = guarded[len(answer) :]
        if suffix:
            writer({"type": "token", "content": suffix})

    return {
        "answer": guarded,
        "hallucination_passed": is_grounded,
        "messages": [AIMessage(content=guarded)],
    }


async def persist_turn_node(state: ChatGraphState, config: RunnableConfig, writer: StreamWriter) -> dict:
    """Persist structured turn messages, cache safe answers, update rolling summary & user memories."""
    rt = _get_runtime(config)
    db = rt.db if rt.db_available else None
    conv_id = state["conversation_id"]
    owner_id = state["owner_id"]
    answer = state.get("answer") or ""
    intent = state.get("intent", "general")
    confidence = float(state.get("confidence") or 0.0)
    elapsed_ms = int((time.time() * 1000) - float(state.get("start_time_ms") or (time.time() * 1000)))

    saved_ids: Optional[Dict[str, str]] = None
    summary_res: Dict[str, Any] = {"updated": False}
    extracted_mems: List[Any] = []

    if db is not None:
        try:
            conv, _ = await resolve_or_create_conversation(
                db=db,
                conversation_id=conv_id,
                owner_id=owner_id,
                first_message=state["original_question"],
                create_if_missing=True,
            )

            saved_ids = await persist_turn(
                db=db,
                conversation=conv,
                owner_id=owner_id,
                question=state["original_question"],
                answer=answer,
                intent=intent,
                model_used=state.get("model_used"),
                confidence=confidence,
                citations=state.get("citations") or [],
                response_time_ms=max(1, elapsed_ms),
                extra_metadata={
                    "contextualized_question": state.get("contextualized_question"),
                    "context_dependent": bool(state.get("context_dependent", False)),
                    "rewrite_method": state.get("rewrite_method"),
                    "route": state.get("route"),
                },
            )

            # Global semantic cache update strictly ONLY for standalone public university RAG queries
            if (
                state.get("route") == "rag"
                and not state.get("context_dependent")
                and not state.get("is_personal")
                and not state.get("cached")
                and intent not in NON_CACHEABLE_INTENTS
                and confidence >= 0.45
                and answer
            ):
                await set_cached_response(
                    state["contextualized_question"],
                    {
                        "answer": answer,
                        "intent": intent,
                        "confidence": confidence,
                        "citations": state.get("citations") or [],
                        "model": state.get("model_used"),
                    },
                    context_dependent=bool(state.get("context_dependent", False)),
                    is_personal=bool(state.get("is_personal", False)),
                    intent=intent,
                    cache_key_query=state["contextualized_question"],
                )

            # Layer 2: Incremental rolling summary check
            summary_res = await maybe_update_summary(db=db, conversation_id=conv.id, owner_id=owner_id)

            # Layer 3: Personal long-term memory extraction
            extracted_mems = await extract_and_store_long_term_memories(
                db=db,
                owner_id=owner_id,
                conversation_id=conv.id,
                question=state["original_question"],
                answer=answer,
            )

            # Commit BEFORE emitting SSE meta/done so subsequent HTTP/refresh reads immediately see persisted state
            if rt.owns_db_session or rt.auto_commit:
                await db.commit()
            else:
                await db.flush()
            conv_id = conv.id
        except Exception as e:
            if not is_db_connection_error(e):
                raise
            try:
                await db.rollback()
            except Exception:
                pass
            rt.db = None
            rt.db_available = False
            saved_ids = None
            logger.warning(f"⚠️ DB unavailable during persist_turn_node ({e}); persisting in fallback store")

    if saved_ids is None:
        saved_ids = fallback_store.persist_turn(
            conversation_id=conv_id,
            owner_id=owner_id,
            question=state["original_question"],
            answer=answer,
            intent=intent,
            model_used=state.get("model_used"),
            confidence=confidence,
            citations=state.get("citations") or [],
            extra_metadata={
                "contextualized_question": state.get("contextualized_question"),
                "context_dependent": bool(state.get("context_dependent", False)),
                "rewrite_method": state.get("rewrite_method"),
                "route": state.get("route"),
                "fallback": True,
            },
        )

    writer(
        {
            "type": "meta",
            "chat_id": saved_ids["chat_history_id"],
            "session_id": conv_id,
            "conversation_id": conv_id,
            "guest_token": rt.guest_token,
            "intent": intent,
            "confidence": confidence,
            "cached": bool(state.get("cached", False)),
            "context_dependent": bool(state.get("context_dependent", False)),
            "contextualized_question": state.get("contextualized_question"),
            "citations": state.get("citations") or [],
            "model": state.get("model_used"),
            "retrieval_time_ms": int(state.get("retrieval_time_ms") or 0),
            "memory_latency_ms": int(state.get("memory_latency_ms") or 0),
            "auth_url": state.get("auth_url"),
            "debug_prompt": state.get("internal_prompt") if state.get("debug") else None,
        }
    )
    writer({"type": "done"})

    return {
        "chat_history_id": saved_ids["chat_history_id"],
        "summary_updated": bool(summary_res.get("updated", False)),
        "memories_extracted": len(extracted_mems),
    }


def _build_workflow() -> StateGraph:
    global _workflow_builder
    if _workflow_builder is not None:
        return _workflow_builder

    builder = StateGraph(ChatGraphState)
    builder.add_node("load_context", load_context_node)
    builder.add_node("contextualize", contextualize_node)
    builder.add_node("route_and_cache", route_and_cache_node)
    builder.add_node("fast_response", fast_response_node)
    builder.add_node("nbn_tool", nbn_tool_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("generate", generate_node)
    builder.add_node("validate", validate_node)
    builder.add_node("persist_turn", persist_turn_node)

    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "contextualize")
    builder.add_edge("contextualize", "route_and_cache")
    builder.add_conditional_edges(
        "route_and_cache",
        _branch_after_routing,
        {
            "fast_response": "fast_response",
            "nbn_tool": "nbn_tool",
            "rag": "retrieve",
        },
    )
    builder.add_edge("fast_response", "persist_turn")
    builder.add_edge("nbn_tool", "persist_turn")
    builder.add_edge("retrieve", "generate")
    builder.add_edge("generate", "validate")
    builder.add_edge("validate", "persist_turn")
    builder.add_edge("persist_turn", END)

    _workflow_builder = builder
    return _workflow_builder


def _build_initial_state(
    *,
    question: str,
    conversation_id: str,
    owner_id: str,
    student_email: Optional[str] = None,
    student_name: Optional[str] = None,
    is_authenticated: bool = False,
    bypass_cache: bool = False,
    debug: bool = False,
) -> Dict[str, Any]:
    prep = preprocess_query(question)
    nlp_dict = prep if isinstance(prep, dict) else {"original_query": question, "clean_query": str(prep)}
    clean_q = nlp_dict.get("clean_query") or question.strip()
    return {
        "messages": [HumanMessage(content=question.strip())],
        "conversation_id": conversation_id,
        "owner_id": owner_id,
        "student_email": student_email,
        "student_name": student_name,
        "original_question": question.strip(),
        "clean_question": clean_q,
        "nlp_info": nlp_dict,
        "is_authenticated": is_authenticated,
        "bypass_cache": bypass_cache,
        "debug": debug,
        "conversation_title": "New Conversation",
        "summary": "",
        "recent_history": [],
        "long_term_memories": [],
        "memory_cache_hit": False,
        "memory_latency_ms": 0,
        "checkpoint_latency_ms": 0,
        "contextualized_question": clean_q,
        "context_dependent": False,
        "needs_clarification": False,
        "clarification_message": None,
        "rewrite_method": "pending",
        "intent": "general",
        "department": None,
        "entities_mentioned": [],
        "route": "rag",
        "nbn_tool_name": None,
        "nbn_is_mixed": False,
        "is_personal": False,
        "retrieved_chunks": [],
        "graph_results": [],
        "answer": "",
        "citations": [],
        "model_used": "",
        "confidence": 0.0,
        "cached": False,
        "auth_url": None,
        "internal_prompt": None,
        "hallucination_passed": True,
        "retrieval_time_ms": 0,
        "chat_history_id": None,
        "summary_updated": False,
        "memories_extracted": 0,
        "start_time_ms": time.time() * 1000.0,
    }


async def run_chat_pipeline(
    *,
    question: str,
    conversation_id: str,
    owner_id: str,
    db: Optional[AsyncSession] = None,
    student_email: Optional[str] = None,
    student_name: Optional[str] = None,
    is_authenticated: bool = False,
    bypass_cache: bool = False,
    debug: bool = False,
    langfuse_trace: Any = None,
    greeting_resolver: Optional[Callable[[str], Optional[str]]] = None,
    guest_token: Optional[str] = None,
    db_available: bool = True,
) -> Dict[str, Any]:
    """Execute the full persistent LangGraph workflow non-streaming and return final state dict."""
    graph = await ensure_compiled_graph()
    owns_session = db is None and db_available
    if db is None and db_available:
        async with async_session() as session:
            return await run_chat_pipeline(
                question=question,
                conversation_id=conversation_id,
                owner_id=owner_id,
                db=session,
                student_email=student_email,
                student_name=student_name,
                is_authenticated=is_authenticated,
                bypass_cache=bypass_cache,
                debug=debug,
                langfuse_trace=langfuse_trace,
                greeting_resolver=greeting_resolver,
                guest_token=guest_token,
                db_available=True,
            )

    runtime = GraphRuntime(
        db=db if db_available else None,
        langfuse_trace=langfuse_trace,
        greeting_resolver=greeting_resolver,
        stream_tokens=False,
        guest_token=guest_token,
        owns_db_session=owns_session,
        db_available=db_available,
    )
    input_state = _build_initial_state(
        question=question,
        conversation_id=conversation_id,
        owner_id=owner_id,
        student_email=student_email,
        student_name=student_name,
        is_authenticated=is_authenticated,
        bypass_cache=bypass_cache,
        debug=debug,
    )
    config: RunnableConfig = {
        "configurable": {
            "thread_id": conversation_id,
            "runtime": runtime,
        }
    }
    return await graph.ainvoke(input_state, config=config)


async def stream_chat_pipeline(
    *,
    question: str,
    conversation_id: str,
    owner_id: str,
    db: Optional[AsyncSession],
    student_email: Optional[str] = None,
    student_name: Optional[str] = None,
    is_authenticated: bool = False,
    bypass_cache: bool = False,
    debug: bool = False,
    langfuse_trace: Any = None,
    greeting_resolver: Optional[Callable[[str], Optional[str]]] = None,
    guest_token: Optional[str] = None,
    db_available: bool = True,
):
    """Execute the exact same persistent LangGraph workflow while streaming SSE custom events."""
    graph = await ensure_compiled_graph()
    runtime = GraphRuntime(
        db=db if db_available else None,
        langfuse_trace=langfuse_trace,
        greeting_resolver=greeting_resolver,
        stream_tokens=True,
        guest_token=guest_token,
        owns_db_session=False,
        db_available=db_available,
    )
    input_state = _build_initial_state(
        question=question,
        conversation_id=conversation_id,
        owner_id=owner_id,
        student_email=student_email,
        student_name=student_name,
        is_authenticated=is_authenticated,
        bypass_cache=bypass_cache,
        debug=debug,
    )
    config: RunnableConfig = {
        "configurable": {
            "thread_id": conversation_id,
            "runtime": runtime,
        }
    }
    async for mode, chunk in graph.astream(
        input_state, config=config, stream_mode=["custom", "values"]
    ):
        if mode == "custom" and isinstance(chunk, dict):
            yield chunk
