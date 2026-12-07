"""
LangGraph Chat Orchestrator — stateful multi-step RAG pipeline.

Flow:
  classify → rewrite → retrieve → rerank → route_model → generate → validate

Why LangGraph over plain LangChain:
- Explicit state machine (no hidden magic)
- Conditional routing (3B vs 7B based on complexity)
- Each node is independently testable
- Easy to add new agents (NOC checker, result lookup) later
"""

import time
import logging
from typing import Dict, List, Optional, TypedDict, Annotated
from dataclasses import dataclass, field

from app.config import get_settings
from app.services.intent_router import classify_intent
from app.services.query_rewriter import rewrite_query
from app.services.embeddings import generate_embedding
from app.services.pgvector_store import get_pgvector_store
from app.services.graph_retriever import (
    retrieve_relationship_context, expand_query_with_graph,
)
from app.services.reranker import rerank
from app.services.llm_service import generate_response, needs_escalation
from app.services.memory import get_session_context, save_turn, format_memory_for_prompt
from app.core.content_filter import add_hallucination_guard

logger = logging.getLogger(__name__)
settings = get_settings()


# ── State Definition ─────────────────────────────────────

class ChatState(TypedDict, total=False):
    """State passed through the LangGraph pipeline."""
    # Input
    question: str
    session_id: str
    # Router
    intent: str
    department: Optional[str]
    is_greeting: bool
    is_out_of_scope: bool
    # Rewriter
    rewritten_query: str
    # Graph expansion
    graph_results: List[Dict]
    graph_expansion: List[str]
    retrieval_query: str
    reasoning_chain: List[Dict]
    # Retrieval
    context_chunks: List[Dict]
    # Memory
    memory_context: str
    # Generation
    answer: str
    # Observability
    langfuse_trace: Optional[any]  # root Langfuse trace, threaded through pipeline
    confidence: float
    sources_used: List[int]
    model_used: str
    # Metadata
    response_time_ms: int
    citations: List[Dict]
    prompt_debug: Dict


# ── Pipeline Nodes ───────────────────────────────────────

async def classify_node(state: ChatState) -> ChatState:
    """Classify intent using rule-based router (zero latency)."""
    result = classify_intent(state["question"])
    state["intent"] = result["intent"]
    state["department"] = result.get("department")
    state["is_greeting"] = result["is_greeting"]
    state["is_out_of_scope"] = result["is_out_of_scope"]
    logger.debug(f"Intent: {result['intent']}, Dept: {result.get('department')}")
    return state


async def rewrite_node(state: ChatState) -> ChatState:
    """Rewrite query for better retrieval using Qwen 3B."""
    state["rewritten_query"] = await rewrite_query(
        state["question"], state["intent"]
    )
    return state


async def load_memory_node(state: ChatState) -> ChatState:
    """Load session memory for context-aware responses."""
    if state.get("session_id"):
        ctx = await get_session_context(state["session_id"])
        state["memory_context"] = format_memory_for_prompt(ctx)
    else:
        state["memory_context"] = ""
    return state


async def graph_expand_node(state: ChatState, db) -> ChatState:
    """
    Knowledge-graph expansion (runs before retrieval).

    1. Pull relationship-fact chunks for the query → folded into RRF later.
    2. Expand the retrieval query with related entity names → better recall.

    Fully defensive: any failure (empty graph, DB issue) degrades to plain
    hybrid retrieval without affecting the answer.
    """
    state.setdefault("graph_results", [])
    state.setdefault("graph_expansion", [])
    base_query = state.get("rewritten_query", state["question"])
    state["retrieval_query"] = base_query

    if not settings.GRAPH_RETRIEVAL_ENABLED:
        return state

    try:
        graph_chunks = await retrieve_relationship_context(db, state["question"])
        state["graph_results"] = graph_chunks
        # Carry the reasoning steps forward (used by explainable responses in Phase 8).
        state["reasoning_chain"] = [c["reasoning"] for c in graph_chunks if c.get("reasoning")]

        expansion = await expand_query_with_graph(db, state["question"])
        state["graph_expansion"] = expansion
        if expansion:
            # Append related entity names to broaden recall without losing the original.
            extra = " ".join(expansion[:8])
            state["retrieval_query"] = f"{base_query} {extra}".strip()
        logger.info(
            f"Graph expansion: {len(graph_chunks)} facts, "
            f"{len(expansion)} related entities"
        )
    except Exception as e:
        logger.warning(f"Graph expansion failed (degrading to hybrid only): {e}")
        state["graph_results"] = []

    return state


async def retrieve_node(state: ChatState, db) -> ChatState:
    """Hybrid retrieval: BM25 + pgvector semantic (+ knowledge graph) with quality filtering."""
    store = get_pgvector_store()
    query = state.get("retrieval_query") or state.get("rewritten_query", state["question"])

    # Generate query embedding
    query_embedding = await generate_embedding(query)

    # Hybrid search — don't over-restrict by category so faculty/person queries still work.
    # Graph results (if any) are fused via RRF using the configurable graph weight.
    results = await store.hybrid_search(
        db=db,
        query=query,
        query_embedding=query_embedding,
        top_k=settings.RETRIEVAL_TOP_K,
        category=None,  # Always search full index; RRF scoring handles relevance
        graph_results=state.get("graph_results") or None,
    )

    # ── Post-retrieval quality filter ──────────────────────
    # Discard chunks that are redirect/placeholder text — they add noise and
    # cause the LLM to produce "see the document" non-answers.
    REDIRECT_PHRASES = [
        "faculty_profiles.md",
        "refer to the document",
        "please visit",
        "for specific details",
        "visit the official website",
        "visit http",
        "see the document",
        "please check",
        "you may refer",
        "for more information, please",
    ]

    filtered = []
    for chunk in results:
        text_lower = chunk["text"].lower()
        is_redirect = any(phrase in text_lower for phrase in REDIRECT_PHRASES)
        # Only drop a chunk if it's a redirect AND short (likely a placeholder, not real content)
        if is_redirect and len(chunk["text"]) < 400:
            logger.debug(f"Filtered redirect chunk: {chunk['text'][:80]}...")
            continue
        filtered.append(chunk)

    # If we filtered everything, fall back to original results to avoid empty context
    state["context_chunks"] = filtered if filtered else results
    logger.info(f"Retrieved {len(results)} chunks, {len(filtered)} after quality filter")
    return state


async def rerank_node(state: ChatState) -> ChatState:
    """Rerank retrieved chunks using cross-encoder."""
    if state.get("context_chunks"):
        state["context_chunks"] = rerank(
            question=state["question"],
            candidates=state["context_chunks"],
            top_k=settings.RERANK_TOP_K,
        )
    return state


async def generate_node(state: ChatState) -> ChatState:
    """Generate response using fast or escalation model based on complexity."""
    use_7b = needs_escalation(state["question"], state.get("context_chunks", []))

    result = await generate_response(
        question=state["question"],
        context_chunks=state.get("context_chunks", []),
        memory_context=state.get("memory_context", ""),
        use_escalation=use_7b,
        langfuse_trace=state.get("langfuse_trace"),  # threads trace for span nesting
    )

    state["answer"] = result["answer"]
    state["confidence"] = result.get("confidence", 0.5)
    # [OLLAMA — DISABLED] Originally: state["model_used"] = result.get("model_used", settings.OLLAMA_MODEL)
    # [GROQ] Default to Groq model
    state["model_used"] = result.get("model_used", getattr(settings, "GROQ_MODEL", "qwen/qwen3.8-27b"))

    # Store prompt debugging info
    from app.services.llm_service import build_rag_prompt, SYSTEM_PROMPT
    state["prompt_debug"] = {
        "system": SYSTEM_PROMPT,
        "user_query": state.get("rewritten_query", state["question"]),
        "full_prompt": build_rag_prompt(state["question"], state.get("context_chunks", []), state.get("memory_context", "")),
        "retrieved_chunks": [c.get("text") for c in state.get("context_chunks", [])]
    }

    return state


async def validate_node(state: ChatState) -> ChatState:
    """Add hallucination guard and build citations."""
    # Hallucination guard
    has_context = bool(state.get("context_chunks"))
    state["answer"] = add_hallucination_guard(
        state["answer"], state.get("confidence", 0), has_context
    )

    # Build citations from used sources (preserve all top chunks with content)
    citations = []
    for chunk in state.get("context_chunks", [])[:8]:
        citations.append({
            "id": chunk.get("id", ""),
            "chunk_id": chunk.get("id", ""),
            "chunk_index": chunk.get("chunk_index", 0),
            "title": chunk.get("filename", "Unknown Document"),
            "filename": chunk.get("filename", "Unknown Document"),
            "url": chunk.get("source_url") or None,
            "chunk_text": chunk.get("text") or chunk.get("chunk_text") or "",
            "category": chunk.get("category", ""),
            "relevance_score": round(chunk.get("rerank_score", chunk.get("score", 0)), 3),
            "source_type": chunk.get("source_type", "uploaded"),
            "trust_score": float(chunk.get("trust_score", 0.5)),
        })
    state["citations"] = citations

    # Save to memory
    if state.get("session_id"):
        await save_turn(
            state["session_id"],
            state["question"],
            state["answer"],
        )

    return state


# ── Greeting / Out-of-Scope Handlers ────────────────────

GREETING_RESPONSES = [
    "Hello! 👋 I'm the MITS AI Assistant. I can help you with admissions, placements, academics, hostel info, NOC, and more. What would you like to know?",
    "Hi there! 😊 I'm here to help with anything about MITS Gwalior. Ask me about placements, courses, hostels, scholarships, or anything else!",
    "Namaste! 🙏 Welcome to the MITS AI Assistant. How can I help you today?",
]

OUT_OF_SCOPE_RESPONSE = (
    "I'm the MITS AI Assistant and I specialize in answering questions about "
    "Madhav Institute of Technology & Science, Gwalior. I can help with:\n\n"
    "- 🎓 **Admissions** & eligibility\n"
    "- 💼 **Placements** & companies\n"
    "- 📚 **Academics** & syllabus\n"
    "- 🏠 **Hostel** & facilities\n"
    "- 📄 **NOC** & certificates\n"
    "- 🏅 **Scholarships**\n\n"
    "Please ask me something related to MITS!"
)


# ── Main Pipeline ────────────────────────────────────────

async def run_chat_pipeline(
    question: str,
    session_id: str,
    db,
    langfuse_trace=None,
) -> ChatState:
    """
    Execute the full LangGraph-style pipeline.

    Steps:
    1. Classify intent (rule-based, 0ms)
    2. Handle greeting/out-of-scope shortcuts
    3. Load session memory
    4. Rewrite query (Qwen 3B, ~1s)
    5. Hybrid retrieve (pgvector + BM25)
    6. Rerank (cross-encoder)
    7. Generate (fast or escalation model based on complexity)
    8. Validate (hallucination guard + citations)
    """
    start_time = time.time()

    state: ChatState = {
        "question": question,
        "session_id": session_id,
        "context_chunks": [],
        "citations": [],
        "langfuse_trace": langfuse_trace,  # threaded to generate_node for span nesting
    }

    # Step 1: Classify
    state = await classify_node(state)

    # Step 2: Shortcuts
    if state["is_greeting"]:
        import random
        state["answer"] = random.choice(GREETING_RESPONSES)
        state["confidence"] = 1.0
        state["model_used"] = "rule"
        state["intent"] = "greeting"
        state["response_time_ms"] = int((time.time() - start_time) * 1000)
        return state

    if state["is_out_of_scope"]:
        state["answer"] = OUT_OF_SCOPE_RESPONSE
        state["confidence"] = 1.0
        state["model_used"] = "rule"
        state["response_time_ms"] = int((time.time() - start_time) * 1000)
        return state

    # Step 3: Load memory
    state = await load_memory_node(state)

    # Step 4: Rewrite query
    state = await rewrite_node(state)

    # Step 4b: Graph expansion (relationship facts + entity-based query expansion)
    state = await graph_expand_node(state, db)

    # Step 5: Retrieve (hybrid + graph fusion)
    state = await retrieve_node(state, db)

    # Step 6: Rerank
    state = await rerank_node(state)

    # Step 7: Generate
    state = await generate_node(state)

    # Step 8: Validate
    state = await validate_node(state)

    state["response_time_ms"] = int((time.time() - start_time) * 1000)
    return state
