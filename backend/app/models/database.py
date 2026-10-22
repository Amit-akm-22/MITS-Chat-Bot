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

def _get_async_database_url(url: str) -> str:
    """Ensure DATABASE_URL uses the asyncpg driver required by SQLAlchemy async engine."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://") and not url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url

db_url = _get_async_database_url(settings.DATABASE_URL)

engine = create_async_engine(
    db_url,
    echo=settings.DEBUG,
    pool_size=10,
    max_overflow=5,
    pool_pre_ping=True,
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

class ChatHistory(Base):
    """Individual chat interaction log."""
    __tablename__ = "chat_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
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


# ── Database Lifecycle ───────────────────────────────────

async def init_db():
    """Create all tables and enable pgvector extension."""
    async with engine.begin() as conn:
        # Enable PostgreSQL extensions
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        # Create all tables
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncSession:
    """Dependency for injecting database sessions."""
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
