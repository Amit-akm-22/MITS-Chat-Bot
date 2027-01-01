"""
In-memory DB-resilient fallback store & seed knowledge retriever.

Activated ONLY when PostgreSQL is unreachable (e.g., cold DNS/network failure or
unconfigured DATABASE_URL in cloud deployments), ensuring the chatbot never fails
with HTTP 500/502 while still enforcing strict owner_id conversation isolation and
grounded MITS Gwalior retrieval from bundled seed files.
"""

from __future__ import annotations

import asyncio
import csv
import logging
import math
import re
import socket
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

_SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed"
_MAX_FALLBACK_CONVS = 500
_MAX_MSGS_PER_CONV = 80

_STOPWORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "am", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "by", "with", "from", "as", "and", "or",
    "not", "what", "which", "who", "whom", "whose", "where", "when", "why", "how",
    "do", "does", "did", "can", "could", "will", "would", "shall", "should", "may",
    "might", "about", "tell", "me", "please", "give", "show", "get", "know", "any",
    "this", "that", "these", "those", "it", "its", "my", "your", "our", "their",
})


def is_db_connection_error(exc: Exception) -> bool:
    """Return True when an exception indicates PostgreSQL transport/DNS/connectivity failure."""
    msg = str(exc).lower()
    if isinstance(exc, (OSError, TimeoutError, ConnectionError)):
        return True
    name = type(exc).__name__.lower()
    if any(k in name for k in ("operationalerror", "interfaceerror", "gaierror", "connection")):
        return True
    if any(
        needle in msg
        for needle in (
            "name or service not known",
            "could not translate host name",
            "connection refused",
            "connection timed out",
            "timeout",
            "sslmode",
            "channel_binding",
            "does not exist",
            "cannot connect",
            "network is unreachable",
            "server closed the connection unexpectedly",
            "the database system is starting up",
        )
    ):
        return True
    orig = getattr(exc, "orig", None)
    if orig is not None and orig is not exc:
        return is_db_connection_error(orig)
    return False


async def can_resolve_db_host(dsn: str, timeout: float = 1.5) -> bool:
    """Quickly verify whether the PostgreSQL hostname in DSN resolves via DNS."""
    try:
        parts = urlsplit((dsn or "").strip())
        host = parts.hostname
        port = parts.port or 5432
        if not host:
            return False
        await asyncio.wait_for(
            asyncio.to_thread(socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM),
            timeout=timeout,
        )
        return True
    except Exception:
        return False


@dataclass
class FallbackMessage:
    id: str
    conversation_id: str
    user_id: str
    role: str
    content: str
    metadata_json: Dict[str, Any] = field(default_factory=dict)
    token_count: int = 0
    sequence_num: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class FallbackConversation:
    id: str
    user_id: str
    title: str = "New Conversation"
    summary: Optional[str] = None
    summary_last_message_id: Optional[str] = None
    summary_token_count: int = 0
    message_count: int = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_message_at: Optional[datetime] = None
    deleted_at: Optional[datetime] = None


class FallbackMemoryStore:
    """Bounded, owner-isolated in-memory conversation store for DB-outage resilience."""

    def __init__(self) -> None:
        self._conversations: Dict[str, FallbackConversation] = {}
        self._messages: Dict[str, List[FallbackMessage]] = {}

    def _evict_if_full(self) -> None:
        if len(self._conversations) < _MAX_FALLBACK_CONVS:
            return
        oldest = sorted(
            self._conversations.values(),
            key=lambda c: c.last_message_at or c.updated_at or c.created_at,
        )
        for conv in oldest[: max(1, len(oldest) // 5)]:
            self._conversations.pop(conv.id, None)
            self._messages.pop(conv.id, None)

    def resolve_or_create_conversation(
        self,
        conversation_id: Optional[str],
        owner_id: str,
        first_message: Optional[str] = None,
        create_if_missing: bool = True,
    ) -> Tuple[FallbackConversation, bool]:
        from app.services.memory import (
            ConversationAccessError,
            ConversationNotFoundError,
            derive_conversation_title,
        )

        if not owner_id:
            raise ConversationAccessError("Verified user or guest ownership is required")

        target_id = (conversation_id or "").strip() or None
        if target_id and target_id in self._conversations:
            existing = self._conversations[target_id]
            if existing.deleted_at is not None:
                raise ConversationNotFoundError("Conversation has been deleted")
            if existing.user_id != owner_id:
                raise ConversationAccessError("You do not have access to this conversation")
            return existing, False

        if not create_if_missing:
            raise ConversationNotFoundError("Conversation not found")

        self._evict_if_full()
        if target_id and len(target_id) > 36:
            target_id = str(uuid.uuid5(uuid.NAMESPACE_URL, target_id))

        conv = FallbackConversation(
            id=target_id or str(uuid.uuid4()),
            user_id=owner_id,
            title=derive_conversation_title(first_message),
        )
        self._conversations[conv.id] = conv
        self._messages[conv.id] = []
        return conv, True

    def verify_owner(self, conversation_id: str, owner_id: str) -> FallbackConversation:
        from app.services.memory import ConversationAccessError, ConversationNotFoundError

        conv = self._conversations.get(conversation_id)
        if conv is None or conv.deleted_at is not None:
            raise ConversationNotFoundError("Conversation not found")
        if not owner_id or conv.user_id != owner_id:
            raise ConversationAccessError("You do not have access to this conversation")
        return conv

    def list_conversations(
        self, owner_id: str, limit: int = 50, offset: int = 0
    ) -> Tuple[List[FallbackConversation], int]:
        if not owner_id:
            return [], 0
        owned = [
            c
            for c in self._conversations.values()
            if c.user_id == owner_id and c.deleted_at is None
        ]
        owned.sort(
            key=lambda c: c.last_message_at or c.created_at,
            reverse=True,
        )
        return owned[offset : offset + limit], len(owned)

    def get_conversation_detail(
        self, conversation_id: str, owner_id: str
    ) -> Tuple[FallbackConversation, List[FallbackMessage]]:
        conv = self.verify_owner(conversation_id, owner_id)
        msgs = list(self._messages.get(conv.id, []))
        return conv, msgs

    def rename_conversation(
        self, conversation_id: str, owner_id: str, title: str
    ) -> FallbackConversation:
        conv = self.verify_owner(conversation_id, owner_id)
        clean_title = " ".join(title.strip().split())[:255] or "New Conversation"
        conv.title = clean_title
        conv.updated_at = datetime.now(timezone.utc)
        return conv

    def delete_conversation(self, conversation_id: str, owner_id: str) -> None:
        conv = self.verify_owner(conversation_id, owner_id)
        conv.deleted_at = datetime.now(timezone.utc)
        conv.message_count = 0
        self._messages.pop(conv.id, None)

    def load_context(
        self, conversation_id: str, owner_id: str, recent_limit: int = 12
    ) -> Dict[str, Any]:
        conv = self.verify_owner(conversation_id, owner_id)
        msgs = self._messages.get(conv.id, [])[-recent_limit:]
        serialized = [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "role": m.role,
                "content": m.content,
                "metadata": m.metadata_json,
                "token_count": m.token_count,
                "sequence_num": m.sequence_num,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ]
        return {
            "conversation": conv,
            "summary": conv.summary or "",
            "recent_messages": serialized,
            "cache_hit": False,
        }

    def persist_turn(
        self,
        conversation_id: str,
        owner_id: str,
        question: str,
        answer: str,
        intent: Optional[str] = None,
        model_used: Optional[str] = None,
        confidence: Optional[float] = None,
        citations: Optional[List[Dict[str, Any]]] = None,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, str]:
        from app.services.memory import derive_conversation_title, estimate_tokens

        conv, _ = self.resolve_or_create_conversation(
            conversation_id=conversation_id,
            owner_id=owner_id,
            first_message=question,
            create_if_missing=True,
        )
        msgs = self._messages.setdefault(conv.id, [])
        max_seq = msgs[-1].sequence_num if msgs else 0
        now = datetime.now(timezone.utc)
        chat_history_id = str(uuid.uuid4())
        user_msg_id = str(uuid.uuid4())
        asst_msg_id = str(uuid.uuid4())

        asst_meta: Dict[str, Any] = {
            "chat_history_id": chat_history_id,
            "intent": intent,
            "model_used": model_used,
            "confidence": confidence,
            "citations": citations or [],
        }
        if extra_metadata:
            asst_meta.update(extra_metadata)

        msgs.append(
            FallbackMessage(
                id=user_msg_id,
                conversation_id=conv.id,
                user_id=owner_id,
                role="user",
                content=question,
                metadata_json={"chat_history_id": chat_history_id},
                token_count=estimate_tokens(question),
                sequence_num=max_seq + 1,
                created_at=now,
            )
        )
        msgs.append(
            FallbackMessage(
                id=asst_msg_id,
                conversation_id=conv.id,
                user_id=owner_id,
                role="assistant",
                content=answer,
                metadata_json=asst_meta,
                token_count=estimate_tokens(answer),
                sequence_num=max_seq + 2,
                created_at=now,
            )
        )
        if len(msgs) > _MAX_MSGS_PER_CONV:
            self._messages[conv.id] = msgs[-_MAX_MSGS_PER_CONV:]

        conv.message_count = max_seq + 2
        conv.last_message_at = now
        conv.updated_at = now
        if conv.title == "New Conversation":
            new_title = derive_conversation_title(question)
            if new_title != "New Conversation":
                conv.title = new_title

        return {
            "chat_history_id": chat_history_id,
            "user_message_id": user_msg_id,
            "assistant_message_id": asst_msg_id,
        }


fallback_store = FallbackMemoryStore()


# ── Seed Knowledge In-Memory Corpus & BM25/Lexical Fallback Search ─────────────

_SEED_CHUNKS: Optional[List[Dict[str, Any]]] = None
_SEED_IDF: Dict[str, float] = {}


def _tokenize(text: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


def _load_seed_corpus() -> List[Dict[str, Any]]:
    global _SEED_CHUNKS, _SEED_IDF
    if _SEED_CHUNKS is not None:
        return _SEED_CHUNKS

    chunks: List[Dict[str, Any]] = []
    idx = 0

    gk_path = _SEED_DIR / "golden_knowledge.md"
    if gk_path.exists():
        try:
            raw_md = gk_path.read_text(encoding="utf-8", errors="ignore")
            sections = re.split(r"\n(?=#{2,3}\s+)", raw_md)
            for sec in sections:
                clean = sec.strip()
                if not clean or len(clean) < 30:
                    continue
                first_line = clean.splitlines()[0].lstrip("#").strip()
                # Split very large sections on Q&A / double-newline boundaries while preserving heading
                if len(clean) <= 1800:
                    pieces = [clean]
                else:
                    pieces = []
                    buf = f"### {first_line}\n"
                    for block in clean.split("\n\n"):
                        if len(buf) + len(block) + 2 > 1800 and len(buf) > 100:
                            pieces.append(buf.strip())
                            buf = f"### {first_line}\n{block}\n\n"
                        else:
                            buf += block + "\n\n"
                    if buf.strip():
                        pieces.append(buf.strip())

                for piece in pieces:
                    tokens = _tokenize(piece)
                    chunks.append({
                        "id": f"seed-gk-{idx}",
                        "chunk_id": f"seed-gk-{idx}",
                        "text": piece,
                        "heading": first_line,
                        "filename": "golden_knowledge.md",
                        "source_url": "https://web.mitsgwalior.in",
                        "category": "general",
                        "source_type": "golden_knowledge",
                        "trust_score": 1.0,
                        "rl_reward": 1.0,
                        "chunk_index": idx,
                        "_tokens": Counter(tokens),
                        "_len": max(1, len(tokens)),
                    })
                    idx += 1
        except Exception as e:
            logger.warning(f"Failed loading golden_knowledge.md fallback: {e}")

    faq_path = _SEED_DIR / "mits_faqs.csv"
    if faq_path.exists():
        try:
            with faq_path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    q = (row.get("question") or "").strip()
                    a = (row.get("answer") or "").strip()
                    cat = (row.get("category") or "general").strip()
                    if not q or not a:
                        continue
                    body = f"Q: {q}\nA: {a}"
                    tokens = _tokenize(body)
                    chunks.append({
                        "id": f"seed-faq-{idx}",
                        "chunk_id": f"seed-faq-{idx}",
                        "text": body,
                        "heading": q,
                        "filename": "mits_faqs.csv",
                        "source_url": "https://web.mitsgwalior.in",
                        "category": cat.lower(),
                        "source_type": "golden_knowledge",
                        "trust_score": 1.0,
                        "rl_reward": 1.0,
                        "chunk_index": idx,
                        "_tokens": Counter(tokens),
                        "_len": max(1, len(tokens)),
                    })
                    idx += 1
        except Exception as e:
            logger.warning(f"Failed loading mits_faqs.csv fallback: {e}")

    df: Dict[str, int] = {}
    n_docs = max(1, len(chunks))
    for ch in chunks:
        for tok in ch["_tokens"]:
            df[tok] = df.get(tok, 0) + 1
    _SEED_IDF = {
        tok: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
        for tok, freq in df.items()
    }
    _SEED_CHUNKS = chunks
    logger.info(f"Loaded {len(chunks)} bundled seed chunks for DB-fallback retrieval")
    return chunks


def search_seed_knowledge(query: str, top_k: int = 8) -> List[Dict[str, Any]]:
    """Score and retrieve top-K chunks from bundled golden_knowledge.md and mits_faqs.csv."""
    chunks = _load_seed_corpus()
    if not chunks or not query or not query.strip():
        return []

    q_lower = query.lower().strip()
    q_tokens = _tokenize(query)
    if not q_tokens:
        return []

    avg_len = sum(c["_len"] for c in chunks) / max(1, len(chunks))
    scored: List[Tuple[float, Dict[str, Any]]] = []

    for ch in chunks:
        tf_map = ch["_tokens"]
        doc_len = ch["_len"]
        bm25 = 0.0
        matched = 0
        for tok in q_tokens:
            tf = tf_map.get(tok, 0)
            if tf > 0:
                matched += 1
                idf = _SEED_IDF.get(tok, 1.0)
                k1, b = 1.4, 0.75
                bm25 += idf * ((tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b + b * (doc_len / avg_len))))

        if matched == 0:
            continue

        heading_lower = (ch.get("heading") or "").lower()
        heading_bonus = sum(1.2 for tok in q_tokens if tok in heading_lower)
        coverage_bonus = 2.0 * (matched / max(1, len(set(q_tokens))))
        phrase_bonus = 3.0 if q_lower in (ch.get("text") or "").lower() else 0.0
        total_score = bm25 + heading_bonus + coverage_bonus + phrase_bonus

        entry = {
            "id": ch["id"],
            "chunk_id": ch["chunk_id"],
            "text": ch["text"],
            "filename": ch["filename"],
            "source_url": ch["source_url"],
            "category": ch["category"],
            "source_type": ch["source_type"],
            "trust_score": ch["trust_score"],
            "rl_reward": ch["rl_reward"],
            "chunk_index": ch["chunk_index"],
            "score": round(total_score, 4),
            "rrf_score": round(total_score / 10.0, 4),
            "rerank_score": round(1.0 / (1.0 + math.exp(-min(6.0, total_score * 0.35 - 1.0))), 4),
            "search_type": "seed_fallback",
        }
        scored.append((total_score, entry))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item[1] for item in scored[:top_k]]


def get_seed_documents() -> List[Dict[str, Any]]:
    """Return bundled seed knowledge files as document entries for Admin fallback."""
    chunks = _load_seed_corpus()
    counts: Dict[str, int] = {}
    for ch in chunks:
        fn = ch.get("filename") or "unknown"
        counts[fn] = counts.get(fn, 0) + 1

    now_iso = datetime.now(timezone.utc).isoformat()
    docs: List[Dict[str, Any]] = []
    if "golden_knowledge.md" in counts:
        docs.append({
            "id": "seed-doc-golden",
            "filename": "golden_knowledge.md (bundled fallback)",
            "category": "general",
            "chunk_count": counts["golden_knowledge.md"],
            "created_at": now_iso,
        })
    if "mits_faqs.csv" in counts:
        docs.append({
            "id": "seed-doc-faqs",
            "filename": "mits_faqs.csv (bundled fallback)",
            "category": "faq",
            "chunk_count": counts["mits_faqs.csv"],
            "created_at": now_iso,
        })
    return docs


def get_seed_document_chunks(doc_id: str) -> List[Dict[str, Any]]:
    """Return chunks belonging to a bundled seed document entry."""
    chunks = _load_seed_corpus()
    target_fn = None
    if doc_id == "seed-doc-golden":
        target_fn = "golden_knowledge.md"
    elif doc_id == "seed-doc-faqs":
        target_fn = "mits_faqs.csv"
    if not target_fn:
        return []
    return [
        {
            "id": ch["id"],
            "chunk_index": ch["chunk_index"],
            "content": ch["text"],
            "token_count": len(ch["text"].split()),
        }
        for ch in chunks
        if ch.get("filename") == target_fn
    ]


def search_seed_documents_grouped(query: str, limit: int = 100) -> Dict[str, Any]:
    """Search bundled seed chunks cleanly when PostgreSQL is offline."""
    cleaned = (query or "").strip().lower()
    if not cleaned:
        return {"query": "", "total_documents": 0, "total_chunks": 0, "documents": []}

    chunks = _load_seed_corpus()
    now_iso = datetime.now(timezone.utc).isoformat()
    grouped: Dict[str, Dict[str, Any]] = {}
    matched_count = 0

    for ch in chunks:
        fn = ch.get("filename") or ""
        text_val = ch.get("text") or ""
        if cleaned in text_val.lower() or cleaned in fn.lower():
            doc_id = "seed-doc-golden" if fn == "golden_knowledge.md" else "seed-doc-faqs"
            if doc_id not in grouped:
                grouped[doc_id] = {
                    "id": doc_id,
                    "filename": f"{fn} (bundled fallback)",
                    "category": ch.get("category") or "general",
                    "chunk_count": sum(1 for c in chunks if c.get("filename") == fn),
                    "created_at": now_iso,
                    "matched_chunks": [],
                }
            grouped[doc_id]["matched_chunks"].append({
                "id": ch["id"],
                "chunk_index": ch["chunk_index"],
                "content": text_val,
                "token_count": len(text_val.split()),
            })
            matched_count += 1
            if matched_count >= limit:
                break

    docs_list = list(grouped.values())
    return {
        "query": query.strip(),
        "total_documents": len(docs_list),
        "total_chunks": matched_count,
        "documents": docs_list,
    }


def get_seed_faqs() -> List[Dict[str, Any]]:
    """Return bundled FAQs from mits_faqs.csv for Admin fallback."""
    faq_path = _SEED_DIR / "mits_faqs.csv"
    if not faq_path.exists():
        return []
    out: List[Dict[str, Any]] = []
    try:
        with faq_path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
            for i, row in enumerate(csv.DictReader(f)):
                q = (row.get("question") or "").strip()
                a = (row.get("answer") or "").strip()
                if not q or not a:
                    continue
                try:
                    prio = int(row.get("priority") or 50)
                except ValueError:
                    prio = 50
                out.append({
                    "id": f"seed-faq-{i}",
                    "question": q,
                    "answer": a,
                    "category": (row.get("category") or "General").strip(),
                    "priority": max(0, min(100, prio)),
                    "is_active": True,
                })
    except Exception as e:
        logger.warning(f"Failed loading bundled FAQs fallback: {e}")
    return out


def get_fallback_analytics() -> Dict[str, Any]:
    """Compute live analytics snapshot from in-memory turns + bundled seed files."""
    pairs: List[Dict[str, Any]] = []
    intent_counts: Dict[str, int] = {}
    daily_counts: Dict[str, int] = {}
    confidences: List[float] = []

    for msgs in fallback_store._messages.values():
        pending_q: Optional[FallbackMessage] = None
        for m in msgs:
            if m.role == "user":
                pending_q = m
            elif m.role == "assistant" and pending_q is not None:
                meta = m.metadata_json or {}
                intent = str(meta.get("intent") or "general")
                conf = float(meta.get("confidence") or 0.75)
                confidences.append(conf)
                intent_counts[intent] = intent_counts.get(intent, 0) + 1
                day_key = m.created_at.strftime("%Y-%m-%d")
                daily_counts[day_key] = daily_counts.get(day_key, 0) + 1
                ans_text = m.content or ""
                pairs.append({
                    "id": str(meta.get("chat_history_id") or m.id),
                    "question": pending_q.content,
                    "answer": ans_text[:200] + "..." if len(ans_text) > 200 else ans_text,
                    "full_answer": ans_text,
                    "intent": intent,
                    "confidence": conf,
                    "response_time_ms": int(meta.get("response_time_ms") or 0),
                    "was_helpful": None,
                    "created_at": m.created_at,
                    "session_id": m.conversation_id,
                    "citations": meta.get("citations") or [],
                })
                pending_q = None

    pairs.sort(key=lambda item: item["created_at"], reverse=True)
    total_chats = len(pairs)
    avg_conf = (sum(confidences) / len(confidences)) if confidences else 0.0
    low_conf = sum(1 for c in confidences if c < 0.3)

    return {
        "total_chats": total_chats,
        "total_documents": len(get_seed_documents()),
        "avg_response_time_ms": 0.0,
        "top_categories": [
            {"name": k, "count": v}
            for k, v in sorted(intent_counts.items(), key=lambda x: x[1], reverse=True)[:5]
        ],
        "daily_chat_counts": [
            {"date": k, "count": v} for k, v in sorted(daily_counts.items())
        ],
        "helpful_percentage": 0.0,
        "avg_confidence": round(avg_conf, 3),
        "hallucination_rate": round((low_conf / total_chats * 100.0) if total_chats else 0.0, 2),
        "recent_chats": [
            {
                "id": p["id"],
                "question": p["question"],
                "answer": p["answer"],
                "intent": p["intent"],
                "confidence": p["confidence"],
                "response_time_ms": p["response_time_ms"],
                "was_helpful": p["was_helpful"],
                "created_at": p["created_at"],
            }
            for p in pairs[:10]
        ],
        "all_pairs": pairs,
    }
