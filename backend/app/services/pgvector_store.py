"""
pgvector Store — Hybrid search (BM25 + vector + trust + recency).

Replaces FAISS with PostgreSQL pgvector for production-grade retrieval.
Supports SQL filtering by category/department, trust scoring, and recency boosting.
"""

import uuid
import logging
from typing import Dict, List, Optional
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text, func, and_, or_
import numpy as np

from app.config import get_settings
from app.models.database import DocumentChunk

logger = logging.getLogger(__name__)
settings = get_settings()

_QUERY_STOPWORDS = {
    "what", "which", "when", "where", "who", "whom", "whose", "why", "how",
    "the", "a", "an", "and", "or", "for", "all", "with", "from", "that",
    "this", "there", "their", "about", "tell", "give", "show", "message",
    "information", "details", "mits", "gwalior",
}


class PgVectorStore:
    """Production vector store using PostgreSQL + pgvector."""

    # ── Write Operations ─────────────────────────────────

    async def add_chunks(
        self,
        db: AsyncSession,
        chunks: List[str],
        embeddings: np.ndarray,
        metadata: List[Dict],
    ) -> int:
        """
        Insert document chunks with embeddings into PostgreSQL.

        Args:
            chunks: List of text chunks
            embeddings: (N, 768) numpy array
            metadata: List of dicts with document_id, filename, category, source_url,
                      chunk_index, trust_score (0-1), source_type
        Returns:
            Number of chunks inserted
        """
        inserted = 0
        for i, (chunk_text, emb) in enumerate(zip(chunks, embeddings)):
            meta = metadata[i] if i < len(metadata) else {}
            chunk = DocumentChunk(
                id=str(uuid.uuid4()),
                document_id=meta.get("document_id", ""),
                chunk_text=chunk_text,
                chunk_index=meta.get("chunk_index", i),
                category=meta.get("category", "general"),
                source_url=meta.get("source_url", ""),
                filename=meta.get("filename", ""),
                embedding=emb.tolist(),
                trust_score=float(meta.get("trust_score", 0.5)),
                source_type=meta.get("source_type", "web_crawl"),
            )
            db.add(chunk)
            inserted += 1

        await db.flush()
        logger.info(f"Inserted {inserted} chunks into pgvector")
        return inserted

    # ── Search Operations ────────────────────────────────

    async def semantic_search(
        self,
        db: AsyncSession,
        query_embedding: List[float],
        top_k: int = 10,
        category: Optional[str] = None,
    ) -> List[Dict]:
        """
        Pure vector similarity search using pgvector cosine distance.
        Optionally filtered by category.
        """
        # Build the cosine similarity expression
        embedding_col = DocumentChunk.embedding
        distance_expr = embedding_col.cosine_distance(query_embedding)

        query = (
            select(
                DocumentChunk,
                (1 - distance_expr).label("score"),
            )
            .where(DocumentChunk.embedding.isnot(None))
        )

        if category:
            query = query.where(DocumentChunk.category == category)

        query = query.order_by(distance_expr).limit(top_k)
        result = await db.execute(query)
        rows = result.all()

        return [
            {
                "id": row.DocumentChunk.id,
                "text": row.DocumentChunk.chunk_text,
                "document_id": row.DocumentChunk.document_id,
                "filename": row.DocumentChunk.filename or "",
                "source_url": row.DocumentChunk.source_url or "",
                "category": row.DocumentChunk.category or "",
                "chunk_index": row.DocumentChunk.chunk_index,
                "score": float(row.score),
                "trust_score": float(row.DocumentChunk.trust_score),
                "source_type": row.DocumentChunk.source_type or "web_crawl",
                "search_type": "semantic",
            }
            for row in rows
            if float(row.score) >= settings.SIMILARITY_THRESHOLD
        ]

    async def keyword_search(
        self,
        db: AsyncSession,
        query: str,
        top_k: int = 10,
        category: Optional[str] = None,
    ) -> List[Dict]:
        """
        PostgreSQL full-text search (BM25-style) using tsvector.
        """
        ts_query = func.plainto_tsquery("english", query)
        # Include document metadata in the searchable text. Many crawled pages
        # split the page title away from the body chunks, so a query like
        # "vice chancellor message for students" should still match chunks whose
        # body says "To Our Students..." and whose filename carries the title.
        searchable_text = func.concat_ws(
            " ",
            DocumentChunk.chunk_text,
            func.coalesce(DocumentChunk.filename, ""),
            func.coalesce(DocumentChunk.source_url, ""),
            func.coalesce(DocumentChunk.category, ""),
        )
        ts_vector = func.to_tsvector("english", searchable_text)
        rank = func.ts_rank(ts_vector, ts_query)

        stmt = (
            select(DocumentChunk, rank.label("score"))
            .where(ts_vector.op("@@")(ts_query))
        )

        if category:
            stmt = stmt.where(DocumentChunk.category == category)

        stmt = stmt.order_by(rank.desc()).limit(top_k)
        result = await db.execute(stmt)
        rows = result.all()

        return [
            {
                "id": row.DocumentChunk.id,
                "text": row.DocumentChunk.chunk_text,
                "document_id": row.DocumentChunk.document_id,
                "filename": row.DocumentChunk.filename or "",
                "source_url": row.DocumentChunk.source_url or "",
                "category": row.DocumentChunk.category or "",
                "chunk_index": row.DocumentChunk.chunk_index,
                "score": float(row.score),
                "trust_score": float(row.DocumentChunk.trust_score),
                "source_type": row.DocumentChunk.source_type or "web_crawl",
                "search_type": "keyword",
            }
            for row in rows
        ]

    async def metadata_search(
        self,
        db: AsyncSession,
        query: str,
        top_k: int = 10,
        category: Optional[str] = None,
    ) -> List[Dict]:
        """
        Deterministic title/URL/category search.

        This catches page-title questions that vector search can miss, e.g.
        "vice chancellor message for students" where "Vice Chancellor's Message"
        lives in the filename and "students" lives in the chunk body.
        """
        import re

        terms = [
            t for t in re.findall(r"[a-zA-Z0-9]+", query.lower())
            if len(t) > 3 and t not in _QUERY_STOPWORDS
        ]
        if not terms:
            return []

        searchable_text = func.concat_ws(
            " ",
            DocumentChunk.filename,
            DocumentChunk.source_url,
            DocumentChunk.category,
            DocumentChunk.chunk_text,
        )

        stmt = select(DocumentChunk)
        if category:
            stmt = stmt.where(DocumentChunk.category == category)

        # Require every meaningful term somewhere in metadata+chunk text.
        for term in terms:
            stmt = stmt.where(searchable_text.ilike(f"%{term}%"))

        stmt = stmt.order_by(DocumentChunk.filename, DocumentChunk.chunk_index).limit(top_k)
        result = await db.execute(stmt)
        matched_rows = result.scalars().all()
        if not matched_rows:
            return []

        # If one chunk proves the document is relevant, include neighboring chunks
        # from the same document so the LLM can answer the whole page section.
        doc_ids = list(dict.fromkeys(chunk.document_id for chunk in matched_rows))
        result = await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id.in_(doc_ids))
            .order_by(DocumentChunk.filename, DocumentChunk.chunk_index)
            .limit(top_k)
        )
        rows = result.scalars().all()

        return [
            {
                "id": chunk.id,
                "text": chunk.chunk_text,
                "document_id": chunk.document_id,
                "filename": chunk.filename or "",
                "source_url": chunk.source_url or "",
                "category": chunk.category or "",
                "chunk_index": chunk.chunk_index,
                "score": 1.0,
                "trust_score": float(chunk.trust_score),
                "source_type": chunk.source_type or "web_crawl",
                "search_type": "metadata",
            }
            for chunk in rows
        ]

    @staticmethod
    def _trust_multiplier(trust: float) -> float:
        # Golden Knowledge (trust=1.0) → +60% RRF boost  ← KEY for VERIFIED priority
        # Uploaded docs    (trust=0.75) → +15% RRF boost
        # Web crawl/graph  (≤0.6)       → no boost
        if trust >= 0.99:
            return 1.60
        elif trust >= 0.70:
            return 1.15
        return 1.00

    def _rrf_fuse(self, signals: List, top_k: int) -> List[Dict]:
        """
        Reciprocal Rank Fusion over N weighted signals with trust boosting.

        signals: list of (ranked_results, weight). Each result is a dict carrying
                 'id' and 'trust_score'. Results are merged + deduped by 'id'.
        """
        k = 60  # RRF constant
        rrf_scores: Dict[str, float] = {}
        chunk_map: Dict[str, Dict] = {}

        for ranked_results, weight in signals:
            if not weight:
                continue
            for rank, result in enumerate(ranked_results):
                chunk_id = result["id"]
                base = weight / (k + rank + 1)
                boost = self._trust_multiplier(result.get("trust_score", 0.5))
                rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0.0) + base * boost
                # Keep the richest copy of each chunk (first writer wins identity,
                # but graph chunks carry a 'reasoning' field we don't want to drop).
                if chunk_id not in chunk_map:
                    chunk_map[chunk_id] = result

        sorted_ids = sorted(rrf_scores, key=rrf_scores.get, reverse=True)[:top_k]
        results = []
        for chunk_id in sorted_ids:
            item = chunk_map[chunk_id].copy()
            item["rrf_score"] = rrf_scores[chunk_id]
            results.append(item)
        return results

    async def hybrid_search(
        self,
        db: AsyncSession,
        query: str,
        query_embedding: List[float],
        top_k: int = 15,
        category: Optional[str] = None,
        semantic_weight: float = 0.7,
        keyword_weight: float = 0.3,
        graph_results: Optional[List[Dict]] = None,
    ) -> List[Dict]:
        """
        Reciprocal Rank Fusion (RRF) of semantic + keyword (+ optional graph) search.

        Backward compatible: when `graph_results` is None the fusion is exactly the
        prior semantic+keyword RRF. When graph results are supplied (and graph
        retrieval is enabled), the three signals are fused using the configurable
        VECTOR_WEIGHT / BM25_WEIGHT / GRAPH_WEIGHT.

        Returns merged, deduplicated results ranked by combined score.
        """
        semantic_results = await self.semantic_search(
            db, query_embedding, top_k=top_k, category=category
        )
        keyword_results = await self.keyword_search(
            db, query, top_k=top_k, category=category
        )
        metadata_results = await self.metadata_search(
            db, query, top_k=top_k, category=category
        )

        use_graph = bool(graph_results) and settings.GRAPH_RETRIEVAL_ENABLED
        if use_graph:
            # Three-way fusion with operator-tunable weights.
            signals = [
                (metadata_results, 1.0),
                (semantic_results, settings.VECTOR_WEIGHT),
                (keyword_results, settings.BM25_WEIGHT),
                (graph_results, settings.GRAPH_WEIGHT),
            ]
        else:
            # Preserve historical behaviour for existing callers.
            signals = [
                (metadata_results, 1.0),
                (semantic_results, semantic_weight),
                (keyword_results, keyword_weight),
            ]

        return self._rrf_fuse(signals, top_k)

    # ── Management Operations ────────────────────────────

    async def delete_by_document_id(self, db: AsyncSession, document_id: str) -> int:
        """Remove all chunks for a document."""
        result = await db.execute(
            select(func.count(DocumentChunk.id))
            .where(DocumentChunk.document_id == document_id)
        )
        count = result.scalar() or 0

        await db.execute(
            DocumentChunk.__table__.delete()
            .where(DocumentChunk.document_id == document_id)
        )
        await db.flush()
        logger.info(f"Deleted {count} chunks for document {document_id}")
        return count

    async def get_stats(self, db: AsyncSession) -> dict:
        """Return store statistics."""
        total = await db.execute(select(func.count(DocumentChunk.id)))
        categories = await db.execute(
            select(DocumentChunk.category, func.count(DocumentChunk.id))
            .group_by(DocumentChunk.category)
        )
        return {
            "total_chunks": total.scalar() or 0,
            "dimension": settings.EMBEDDING_DIMENSION,
            "categories": {row[0] or "uncategorized": row[1] for row in categories.all()},
        }

    async def clear(self, db: AsyncSession):
        """Wipe all chunks."""
        await db.execute(DocumentChunk.__table__.delete())
        await db.flush()
        logger.info("pgvector store cleared")


# ── Singleton ────────────────────────────────────────────
_store: Optional[PgVectorStore] = None


def get_pgvector_store() -> PgVectorStore:
    global _store
    if _store is None:
        _store = PgVectorStore()
    return _store
