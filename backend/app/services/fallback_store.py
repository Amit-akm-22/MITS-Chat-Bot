"""
In-memory DB-resilient fallback store & seed knowledge retriever.

Activated ONLY when PostgreSQL is unreachable (e.g., cold DNS/network failure or
unconfigured DATABASE_URL in cloud deployments), ensuring the chatbot never fails
with HTTP 500/502 while still enforcing strict owner_id conversation isolation and
grounded MITS Gwalior retrieval from bundled seed files.
"""

from __future__ import annotations

import csv
import logging
import math
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
