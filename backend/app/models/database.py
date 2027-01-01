"""
SQLAlchemy async database setup and ORM models.
PostgreSQL + pgvector for hybrid vector/relational storage.
"""

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import (
    String, Text, DateTime, Integer, Float, Boolean, JSON,
    ForeignKey, Index, func, text,
)
from pgvector.sqlalchemy import Vector
from datetime import datetime
from typing import Optional, List
import uuid

from app.config import get_settings

settings = get_settings()

def _build_async_engine_config(raw_url: str) -> tuple[str, dict]:
    """Normalize DATABASE_URL for asyncpg and translate sslmode/channel_binding into connect_args."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    url = (raw_url or "").strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://") and not url.startswith("postgresql+asyncpg://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    connect_args: dict = {"timeout": 20}
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        params = parse_qsl(parts.query, keep_blank_values=True)
        filtered: list[tuple[str, str]] = []
        sslmode_val = ""
        ssl_val = ""
        for k, v in params:
            lk = k.lower()
            if lk == "sslmode":
                sslmode_val = v.lower()
            elif lk == "ssl":
                ssl_val = v.lower()
            elif lk == "channel_binding":
                continue
            else:
                filtered.append((k, v))

        needs_ssl = False
        if sslmode_val == "disable" or ssl_val in {"false", "disable", "0", "off"}:
            needs_ssl = False
        elif sslmode_val in {"require", "verify-ca", "verify-full", "prefer", "allow"} or ssl_val in {"true", "require", "1", "on"}:
            needs_ssl = True
        elif any(
            host.endswith(suffix)
            for suffix in (".render.com", ".neon.tech", ".supabase.co", ".supabase.com")
        ):
            needs_ssl = True

        if needs_ssl:
            connect_args["ssl"] = "require"

        # PgBouncer transaction poolers (Neon -pooler, Supabase port 6543/pooler) disallow asyncpg prepared statement caching
        if "-pooler." in host or "pooler.supabase" in host or parts.port == 6543:
            connect_args["statement_cache_size"] = 0

        clean_url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment)
        )
        return clean_url, connect_args
    except Exception:
        return url, connect_args


db_url, _db_connect_args = _build_async_engine_config(settings.DATABASE_URL)

engine = create_async_engine(
    db_url,
    echo=settings.DEBUG,
    pool_size=5,
    max_overflow=5,
    pool_pre_ping=True,
    connect_args=_db_connect_args,
)

async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


# ── Documents ────────────────────────────────────────────

class Document(Base):
    """Ingested document metadata."""
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing, indexed, failed
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    chunks: Mapped[List["DocumentChunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    """
    Document chunks stored with pgvector embeddings.
    Supports hybrid search: semantic (vector) + keyword (tsvector).

    Trust scoring:
      trust_score = 1.0  →  Golden Knowledge (manually verified, highest priority)
      trust_score = 0.75 →  Uploaded documents
      trust_score = 0.5  →  Crawled web pages (default)
    source_type  ∈ {golden_knowledge, uploaded, web_crawl}
    """
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    filename: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    embedding: Mapped[Optional[list]] = mapped_column(Vector(768), nullable=True)
    # ── Golden Knowledge fields ──────────────────────────
    trust_score: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    source_type: Mapped[str] = mapped_column(String(30), default="web_crawl", nullable=False, index=True)
    # ── RL Feedback Bandit fields ────────────────────────
    rl_reward: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    rl_positive_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rl_negative_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped["Document"] = relationship(back_populates="chunks")

    __table_args__ = (
        # HNSW index for fast approximate nearest neighbor search
        Index(
            "ix_chunks_embedding_hnsw",
            embedding,
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        # GIN index for full-text search
        Index(
            "ix_chunks_text_search",
            func.to_tsvector(text("'english'"), chunk_text),
            postgresql_using="gin",
        ),
    )


# ── Knowledge Graph ──────────────────────────────────────

# Allowed entity types — extraction output is validated against this set.
ENTITY_TYPES = (
    "faculty",
    "department",
    "course",
    "subject",
    "event",
    "club",
    "lab",
    "company",
    "placement",
    "notice",
    "research_area",
    "student_service",
)

# Allowed relationship types — keeps the graph schema closed and predictable.
RELATIONSHIP_TYPES = (
    "teaches",
    "offers",
    "belongs_to",
    "participated_in",
    "related_to",
    "organized",
    "located_in",
    "conducts_research_in",
    "provides",
    "mentions",
)


class Entity(Base):
    """
    A canonical node in the knowledge graph (faculty, department, course, …).

    Deduplication strategy:
      - `canonical_name` is the normalized, deduplicated display name
        (e.g. "IT Department" / "Dept. of IT" → "Information Technology Department").
      - `aliases` stores every surface form seen during extraction so future
        mentions resolve to the same node.
      - Uniqueness is enforced on (canonical_name, type): the same string can be
        both a `department` and a `course` without colliding.
    """
    __tablename__ = "kg_entities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(500), nullable=False)              # first-seen surface form
    type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)   # one of ENTITY_TYPES
    canonical_name: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    aliases: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)        # list[str] of surface forms
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    mention_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Optional embedding of the canonical name → enables semantic entity matching / dedup.
    embedding: Mapped[Optional[list]] = mapped_column(Vector(768), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    outgoing: Mapped[List["Relationship"]] = relationship(
        back_populates="source", foreign_keys="Relationship.source_entity_id",
        cascade="all, delete-orphan",
    )
    incoming: Mapped[List["Relationship"]] = relationship(
        back_populates="target", foreign_keys="Relationship.target_entity_id",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_kg_entities_canonical_type", "canonical_name", "type", unique=True),
        # Trigram index for fuzzy name matching during retrieval / dedup.
        Index(
            "ix_kg_entities_name_trgm", "canonical_name",
            postgresql_using="gin", postgresql_ops={"canonical_name": "gin_trgm_ops"},
        ),
    )


class Relationship(Base):
    """
    A directed edge in the knowledge graph: source --[type]--> target.

    Duplicate edges are prevented by a unique constraint on
    (source_entity_id, target_entity_id, relationship_type). When the same edge
    is extracted again we bump `confidence`/`mention_count` instead of inserting.
    """
    __tablename__ = "kg_relationships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    source_entity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("kg_entities.id", ondelete="CASCADE"), index=True
    )
    target_entity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("kg_entities.id", ondelete="CASCADE"), index=True
    )
    relationship_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    mention_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    source_document: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    source_chunk_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    source: Mapped["Entity"] = relationship(
        back_populates="outgoing", foreign_keys=[source_entity_id]
    )
    target: Mapped["Entity"] = relationship(
        back_populates="incoming", foreign_keys=[target_entity_id]
    )

    __table_args__ = (
        Index(
            "ix_kg_rel_unique_edge",
            "source_entity_id", "target_entity_id", "relationship_type",
            unique=True,
        ),
    )


class GraphExtractionLog(Base):
    """
    One row per chunk processed by the entity-extraction pipeline.

    Serves two purposes:
      1. Idempotency — a chunk with a 'success' row is skipped on re-runs.
      2. Admin observability — powers the "Failed Extractions" panel (Phase 7).
    """
    __tablename__ = "kg_extraction_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    chunk_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), default="success", nullable=False, index=True)  # success | failed
    entities_found: Mapped[int] = mapped_column(Integer, default=0)
    relationships_found: Mapped[int] = mapped_column(Integer, default=0)
    model_used: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_kg_extraction_chunk", "chunk_id", unique=True),
    )


# ── Chat ─────────────────────────────────────────────────

class Conversation(Base):
    """Persistent conversation container owned by an authenticated user or signed guest."""
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="New Conversation")
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_last_message_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    summary_token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    last_message_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    messages: Mapped[List["ChatMessage"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="ChatMessage.sequence_num"
    )

    __table_args__ = (
        Index("ix_conversations_user_active", "user_id", "deleted_at", "last_message_at"),
    )


class ChatMessage(Base):
    """Structured individual message inside a persistent conversation."""
    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user | assistant | system | tool
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sequence_num: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")

    __table_args__ = (
        Index("ix_chat_messages_conv_seq", "conversation_id", "sequence_num"),
        Index("ix_chat_messages_user_created", "user_id", "created_at"),
    )


class UserMemory(Base):
    """Long-term user-scoped semantic memory stored cleanly apart from MITS RAG knowledge."""
    __tablename__ = "user_memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    memory_type: Mapped[str] = mapped_column(String(50), nullable=False, default="preference")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    embedding = mapped_column(Vector(settings.EMBEDDING_DIMENSION), nullable=True)
    importance_score: Mapped[float] = mapped_column(Float, default=0.6, nullable=False)
    source_conversation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_user_memories_user_active", "user_id", "is_active"),
        Index("ix_user_memories_canonical", "user_id", "canonical_key"),
    )


class ChatHistory(Base):
    """Individual chat interaction log (used by admin analytics, RLHF, and legacy audit)."""
    __tablename__ = "chat_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    conversation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    citations: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    relevance_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    response_time_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    was_helpful: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    feedback: Mapped[Optional["ChatFeedback"]] = relationship(back_populates="chat", uselist=False)


class ChatFeedback(Base):
    """Detailed feedback for continuous improvement."""
    __tablename__ = "chat_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    chat_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_history.id", ondelete="CASCADE"), unique=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-5
    feedback_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    was_solved: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    chat: Mapped["ChatHistory"] = relationship(back_populates="feedback")


class RLEvent(Base):
    """Audit ledger of every RL reward/penalty event triggered by user feedback."""
    __tablename__ = "rl_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    chat_id: Mapped[str] = mapped_column(String(36), ForeignKey("chat_history.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    user_identifier: Mapped[str] = mapped_column(String(120), default="anonymous", nullable=False)
    intent: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    reward: Mapped[float] = mapped_column(Float, nullable=False)
    reward_delta: Mapped[float] = mapped_column(Float, nullable=False)
    chunks_affected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cache_evicted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    feedback_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class CrawlLog(Base):
    """History of web crawl runs (nightly 12 AM & manual) for admin visibility."""
    __tablename__ = "crawl_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    trigger: Mapped[str] = mapped_column(String(30), default="manual", nullable=False)
    pages_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    chunks_indexed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    errors: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    elapsed_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    summary: Mapped[str] = mapped_column(String(200), default="Completed", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


# ── FAQ ──────────────────────────────────────────────────

class FAQEntry(Base):
    """Curated FAQ entries for common questions."""
    __tablename__ = "faq_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ── Analytics ────────────────────────────────────────────

class AnalyticsEvent(Base):
    """Usage analytics and metrics."""
    __tablename__ = "analytics_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    event_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    event_data: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    session_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
# ── Semantic Cache ─────────────────────────────────────────

class SemanticCache(Base):
    """Semantic cache for LLM responses."""
    __tablename__ = "semantic_cache"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    query: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Optional[list]] = mapped_column(Vector(768), nullable=True)
    response: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        Index(
            "ix_semantic_cache_embedding",
            embedding,
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


# ── MITS NbN Portal OAuth Integration ──────────────────────

class LinkedNbnAccount(Base):
    """
    Secure OAuth 2.0 account linking between chatbot student and MITS NbN Portal.
    Tokens are stored encrypted at rest and never exposed to frontend or LLM context.
    """
    __tablename__ = "linked_nbn_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    chatbot_user_id: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    nbn_student_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    nbn_student_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    nbn_student_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    encrypted_access_token: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_refresh_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    token_type: Mapped[str] = mapped_column(String(50), default="Bearer", nullable=False)
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    scopes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class NbnOAuthState(Base):
    """
    Transient OAuth 2.0 PKCE state record for authorization code flow.
    Enforces state validation, PKCE code_verifier challenge verification, and expiry.
    """
    __tablename__ = "nbn_oauth_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    state: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    code_verifier: Mapped[str] = mapped_column(String(128), nullable=False)
    chatbot_user_id: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    session_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    pending_query: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Ragas Evaluation Persistence ─────────────────────────

class RagasEvalRun(Base):
    """
    Historical record of an offline RAGAS evaluation run.
    Stores aggregate metric scores, quality gate status, and complete environment configuration.
    """
    __tablename__ = "ragas_eval_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(50), default="v1.0", nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(100), nullable=False)
    retrieval_config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(50), default="v2.0-verified", nullable=False)
    total_samples: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # 5 Ragas core metric aggregate scores (0.0 to 1.0)
    faithfulness_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    answer_relevancy_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    context_precision_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    context_recall_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    answer_correctness_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    overall_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    thresholds: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    passed_quality_gate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    triggered_by: Mapped[str] = mapped_column(String(50), default="cli", nullable=False)  # cli | ci | admin_dashboard
    status: Mapped[str] = mapped_column(String(20), default="completed", nullable=False)  # running | completed | failed
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    items: Mapped[List["RagasEvalItem"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", lazy="selectin"
    )


class RagasEvalItem(Base):
    """
    Individual question evaluation result within a RAGAS run.
    Contains question, ground truth, model response, retrieved chunks, and granular metrics.
    """
    __tablename__ = "ragas_eval_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("ragas_eval_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    ground_truth: Mapped[str] = mapped_column(Text, nullable=False)
    generated_answer: Mapped[str] = mapped_column(Text, nullable=False)
    retrieved_contexts: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    faithfulness: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    answer_relevancy: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    context_precision: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    context_recall: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    answer_correctness: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    passed_gate: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    error_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped["RagasEvalRun"] = relationship(back_populates="items")


# ── Database Lifecycle ───────────────────────────────────

async def init_db():
    """Enable pgvector/pg_trgm extensions and create any missing tables cleanly in committed steps."""
    # Step 1: Enable extensions & discover existing tables (committed immediately)
    async with engine.begin() as conn:
        for ext in ("vector", "pg_trgm"):
            try:
                async with conn.begin_nested():
                    await conn.execute(text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))
            except Exception:
                pass

        vec_res = await conn.execute(text("SELECT 1 FROM pg_type WHERE typname = 'vector'"))
        has_vector = bool(vec_res.scalar())
        tables_res = await conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        )
        existing_tables = {row[0] for row in tables_res.fetchall()}

    # Step 2: Only create missing tables (skips ~60 checkfirst roundtrips on subsequent boots)
    if has_vector:
        target_tables = [t for t in Base.metadata.sorted_tables if t.name not in existing_tables]
    else:
        target_tables = [
            t for t in Base.metadata.sorted_tables
            if t.name not in existing_tables
            and not any(col.type.__class__.__name__.lower() == "vector" for col in t.columns)
        ]

    if target_tables:
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(
                    sync_conn, tables=target_tables, checkfirst=True
                )
            )

    # Step 3: Ensure HNSW vector index on user_memories exists
    if has_vector:
        async with engine.begin() as conn:
            try:
                async with conn.begin_nested():
                    await conn.execute(text(
                        "CREATE INDEX IF NOT EXISTS ix_user_memories_embedding_hnsw "
                        "ON user_memories USING hnsw (embedding vector_cosine_ops)"
                    ))
            except Exception:
                pass


async def get_db() -> AsyncSession:
    """Dependency for injecting database sessions."""
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                await session.close()
            except Exception:
                pass
