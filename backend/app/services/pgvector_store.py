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
from sqlalchemy import select, text, func, and_, or_, case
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

_PERSON_QUERY_STOPWORDS = {
    "what", "who", "how", "where", "when", "why", "which", "tell", "explain",
    "describe", "list", "show", "give", "can", "does", "is", "was", "are", "were",
    "do", "me", "about", "the", "a", "an", "in", "at", "of", "for", "to", "from",
    "mits", "gwalior", "faculty", "faculties", "professor", "prof", "dr", "doctor",
    "mr", "mrs", "ms", "shri", "staff", "designation", "email", "contact",
    "department", "dept", "information", "details", "profile", "sir", "madam",
    "qualification", "fee", "fees", "structure", "admission", "admissions",
    "placement", "placements", "hostel", "hostels", "scholarship", "scholarships",
    "exam", "examination", "exams", "syllabus", "curriculum", "moodle", "ims",
    "library", "sports", "club", "clubs", "bus", "transport", "canteen", "course",
    "courses", "branch", "branches", "campus", "ranking", "naac", "nba", "nirf",
    "antiragging", "gate", "cutoff", "result", "results", "attendance", "noc",
    "nodues", "bonafide", "degrees", "degree", "btech", "mtech", "phd", "mba",
    "mca", "ug", "pg", "college", "university", "institute", "teacher", "teachers",
    # ── Contact-field keywords: strip these so "phone number of Nishant Jain"
    # correctly extracts only ["nishant", "jain"] as name tokens ─────────────
    "phone", "number", "mobile", "num", "no", "call", "cell", "landline",
    "get", "find", "know", "need", "want", "please",
}


def _extract_person_name_tokens(query: str) -> Optional[List[str]]:
    """
    Extract person name tokens from a query if it refers to a person name.
    Works for bare names ('nishant jain'), question prefixes ('who is atul chauhan'),
    and expanded queries ('nishant jain MITS Gwalior faculty professor...').
    Returns 1 to 3 name tokens (e.g. ['atul', 'chauhan']) or None.
    """
    import re
    tokens = [
        w for w in re.split(r"\W+", query.lower())
        if w and w not in _PERSON_QUERY_STOPWORDS and len(w) >= 3 and w.isalpha()
    ]
    if 1 <= len(tokens) <= 3:
        return tokens
    return None


def _looks_like_person_query(query: str) -> bool:
    """Return True when the query contains an identifiable person/entity name."""
    return _extract_person_name_tokens(query) is not None


class PgVectorStore:
    """Production vector store using PostgreSQL + pgvector."""

    # ── Write Operations ─────────────────────────────────

    async def add_chunks(
        self,
        db: AsyncSession,
        chunks: List[str],
        embeddings: Optional[np.ndarray],
        metadata: List[Dict],
    ) -> int:
        """
        Insert document chunks with optional embeddings into PostgreSQL.
        If embeddings is None (e.g. cloud deployment without Ollama), chunks are
        stored with embedding=None so keyword, metadata, and person searches still work.
        """
        inserted = 0
        for i, chunk_text in enumerate(chunks):
            meta = metadata[i] if i < len(metadata) else {}
            emb_val = None
            if embeddings is not None and i < len(embeddings):
                raw_emb = embeddings[i]
                emb_val = raw_emb.tolist() if hasattr(raw_emb, "tolist") else list(raw_emb)
            chunk = DocumentChunk(
                id=str(uuid.uuid4()),
                document_id=meta.get("document_id", ""),
                chunk_text=chunk_text,
                chunk_index=meta.get("chunk_index", i),
                category=meta.get("category", "general"),
                source_url=meta.get("source_url", ""),
                filename=meta.get("filename", ""),
                embedding=emb_val,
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
            query = query.where(
                or_(DocumentChunk.category == category, DocumentChunk.source_type == "golden_knowledge")
            )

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
                "rl_reward": float(getattr(row.DocumentChunk, "rl_reward", 1.0) or 1.0),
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

        For person-name style queries (1-4 alpha words, no topic words) we use
        websearch_to_tsquery with quoted phrase syntax so proper nouns are NOT
        stemmed away by the English dictionary. E.g. 'nishant jain' becomes
        the phrase tsquery '"nishant" & "jain"' rather than stemmed tokens.
        """
        # Choose tsquery function based on query type
        if _looks_like_person_query(query):
            # Quoted phrase: preserves names exactly without stemming
            ts_query = func.websearch_to_tsquery("simple", f'"{query}"')
        else:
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

        # For person queries: use 'simple' dictionary (no stemming) so names survive.
        dict_name = "simple" if _looks_like_person_query(query) else "english"
        ts_vector = func.to_tsvector(dict_name, searchable_text)
        rank = func.ts_rank(ts_vector, ts_query)

        stmt = (
            select(DocumentChunk, rank.label("score"))
            .where(ts_vector.op("@@")(ts_query))
        )

        if category:
            stmt = stmt.where(
                or_(DocumentChunk.category == category, DocumentChunk.source_type == "golden_knowledge")
            )

        stmt = stmt.order_by(rank.desc()).limit(top_k)
        result = await db.execute(stmt)
        rows = list(result.all())

        # Relaxed OR full-text fallback when strict AND matching returns few hits (important when vector search is off)
        if len(rows) < 3 and not _looks_like_person_query(query):
            import re as _re
            terms = [
                t for t in _re.findall(r"[a-zA-Z0-9]+", query.lower())
                if len(t) >= 3 and t not in _QUERY_STOPWORDS
            ]
            if terms:
                or_query_str = " | ".join(dict.fromkeys(terms[:8]))
                try:
                    or_ts_query = func.to_tsquery("english", or_query_str)
                    or_rank = func.ts_rank(ts_vector, or_ts_query)
                    or_stmt = (
                        select(DocumentChunk, or_rank.label("score"))
                        .where(ts_vector.op("@@")(or_ts_query))
                    )
                    if category:
                        or_stmt = or_stmt.where(
                            or_(DocumentChunk.category == category, DocumentChunk.source_type == "golden_knowledge")
                        )
                    or_stmt = or_stmt.order_by(or_rank.desc()).limit(top_k)
                    seen_ids = {r.DocumentChunk.id for r in rows}
                    for r in (await db.execute(or_stmt)).all():
                        if r.DocumentChunk.id not in seen_ids:
                            rows.append(r)
                            seen_ids.add(r.DocumentChunk.id)
                            if len(rows) >= top_k:
                                break
                except Exception as or_e:
                    logger.debug(f"Relaxed OR keyword search skipped: {or_e}")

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
                "rl_reward": float(getattr(row.DocumentChunk, "rl_reward", 1.0) or 1.0),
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
            # Allow 3-char terms (short surnames like "rao", "ali") but skip stopwords
            if len(t) > 2 and t not in _QUERY_STOPWORDS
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
            stmt = stmt.where(
                or_(DocumentChunk.category == category, DocumentChunk.source_type == "golden_knowledge")
            )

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
                "rl_reward": float(getattr(chunk, "rl_reward", 1.0) or 1.0),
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
                rl_mult = float(result.get("rl_reward", 1.0) or 1.0)
                rrf_scores[chunk_id] = rrf_scores.get(chunk_id, 0.0) + base * boost * rl_mult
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
        query_embedding: Optional[List[float]] = None,
        top_k: int = 15,
        category: Optional[str] = None,
        semantic_weight: float = 0.7,
        keyword_weight: float = 0.3,
        graph_results: Optional[List[Dict]] = None,
    ) -> List[Dict]:
        """
        Reciprocal Rank Fusion (RRF) of semantic + keyword (+ optional graph) search.
        When `query_embedding` is None (e.g. Ollama unavailable on Render), seamlessly
        runs keyword + metadata + person + Knowledge Graph retrieval without crashing.
        """
        semantic_results: List[Dict] = []
        if query_embedding is not None and len(query_embedding) > 0:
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
            signals = [
                (metadata_results, 1.0),
                (keyword_results, settings.BM25_WEIGHT if semantic_results else max(settings.BM25_WEIGHT, 0.7)),
                (graph_results, settings.GRAPH_WEIGHT),
            ]
            if semantic_results:
                signals.append((semantic_results, settings.VECTOR_WEIGHT))
        else:
            signals = [
                (metadata_results, 1.0),
                (keyword_results, keyword_weight if semantic_results else max(keyword_weight, 0.8)),
            ]
            if semantic_results:
                signals.append((semantic_results, semantic_weight))

        # ── Person-name boost: add direct ILIKE signal for entity queries ──
        # This ensures that if the query looks like a person name (e.g. "nishant jain"),
        # chunks containing that exact name surface even if the cross-encoder or
        # tsquery stemmer would otherwise miss them.
        if _looks_like_person_query(query):
            person_results = await self.person_search(db, query, top_k=top_k)
            if person_results:
                signals.append((person_results, 2.0))  # High weight — exact name match
                logger.debug(f"Person search found {len(person_results)} chunks for '{query}'")

        return self._rrf_fuse(signals, top_k)

    async def person_search(
        self,
        db: AsyncSession,
        query: str,
        top_k: int = 10,
    ) -> List[Dict]:
        """
        Direct ILIKE search for person/entity name queries.

        Uses case-insensitive substring matching on chunk_text + filename so
        a name like "Nishant Jain" or "Atul Chauhan" is found regardless of stemming issues.
        Matches extracted name tokens (ignoring question/filler words) and prioritizes
        faculty profiles, contact directories, and golden knowledge chunks.
        """
        tokens = _extract_person_name_tokens(query)
        if not tokens:
            return []

        searchable = func.concat_ws(
            " ",
            DocumentChunk.chunk_text,
            func.coalesce(DocumentChunk.filename, ""),
            func.coalesce(DocumentChunk.source_url, ""),
        )

        full_name = " ".join(tokens)

        # Prefer chunks from faculty/profile/contact/golden sources
        is_profile_source = or_(
            DocumentChunk.filename.ilike("%faculty%"),
            DocumentChunk.filename.ilike("%contact%"),
            DocumentChunk.filename.ilike("%profile%"),
            DocumentChunk.filename.ilike("%about%"),
            DocumentChunk.filename.ilike("%golden%"),
            DocumentChunk.source_type == "golden_knowledge",
        )

        stmt = select(DocumentChunk)
        # Every extracted name token must appear in searchable text
        for token in tokens:
            stmt = stmt.where(searchable.ilike(f"%{token}%"))

        stmt = stmt.order_by(
            case((searchable.ilike(f"%{full_name}%"), 1), else_=0).desc(),
            case((is_profile_source, 1), else_=0).desc(),
            DocumentChunk.trust_score.desc(),
            DocumentChunk.chunk_index,
        ).limit(top_k)

        result = await db.execute(stmt)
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
                "rl_reward": float(getattr(chunk, "rl_reward", 1.0) or 1.0),
                "source_type": chunk.source_type or "web_crawl",
                "search_type": "person",
            }
            for chunk in rows
        ]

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
