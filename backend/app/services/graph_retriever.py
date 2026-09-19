"""
Graph Retrieval Engine.

Turns a natural-language query into knowledge-graph evidence:

    query → match seed entities → expand neighbourhood (≤ N hops)
          → synthesize relationship "facts" → return as retrieval chunks

The output chunks are shaped EXACTLY like pgvector/BM25 results
(id, text, document_id, score, trust_score, search_type=...) so they flow
unchanged through RRF fusion → cross-encoder rerank → citations → prompt.

Postgres-only: traversal is iterative SQL over kg_relationships (no Neo4j,
no networkx in the hot path).
"""

import logging
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.database import Entity, Relationship
from app.services.graph_extractor import canonical_key, normalize_name

logger = logging.getLogger(__name__)
settings = get_settings()


# Human-readable verb phrases for rendering an edge as a sentence / reasoning step.
_REL_PHRASES = {
    "teaches": "teaches",
    "offers": "offers",
    "belongs_to": "belongs to",
    "participated_in": "participated in",
    "related_to": "is related to",
    "organized": "organized",
    "located_in": "is located in",
    "conducts_research_in": "conducts research in",
    "provides": "provides",
    "mentions": "mentions",
}

# Query stopwords — kept small; only drops obvious noise for entity matching.
_QUERY_STOP = {
    "who", "what", "which", "where", "when", "how", "is", "are", "the", "a", "an",
    "of", "in", "at", "to", "for", "and", "or", "me", "tell", "about", "do", "does",
    "list", "show", "give", "can", "i", "you", "please", "all", "any", "with",
}


def _query_terms(query: str) -> List[str]:
    """Significant unigrams + bigrams from the query, for fuzzy entity matching."""
    words = [w for w in normalize_name(query).split() if w and w not in _QUERY_STOP]
    terms: List[str] = list(words)
    for i in range(len(words) - 1):                 # add bigrams ("artificial intelligence")
        terms.append(f"{words[i]} {words[i + 1]}")
    # Whole cleaned query too (helps multi-word entity names).
    if len(words) > 2:
        terms.append(" ".join(words))
    return terms


# ── Entity matching ──────────────────────────────────────

async def find_entities_by_name(
    db: AsyncSession, query: str, limit: Optional[int] = None,
) -> List[Tuple[Entity, float]]:
    """
    Fuzzy-match a query to seed entities via pg_trgm similarity on canonical_name.

    Returns [(entity, match_score)] sorted by score desc. Match score in [0, 1].
    """
    limit = limit or settings.GRAPH_MAX_ENTITIES_PER_QUERY
    terms = _query_terms(query)
    if not terms:
        return []

    threshold = settings.GRAPH_ENTITY_FUZZY_THRESHOLD
    best: Dict[str, Tuple[Entity, float]] = {}

    for term in terms:
        key = canonical_key(term)
        if not key or len(key) < 3:
            continue
        sim = func.similarity(Entity.canonical_name, key)
        rows = (await db.execute(
            select(Entity, sim.label("score"))
            .where(sim >= threshold)
            .order_by(sim.desc())
            .limit(limit)
        )).all()
        for row in rows:
            ent, score = row.Entity, float(row.score)
            if ent.id not in best or score > best[ent.id][1]:
                best[ent.id] = (ent, score)

    ranked = sorted(best.values(), key=lambda x: x[1], reverse=True)
    return ranked[:limit]


# ── Neighbourhood expansion ──────────────────────────────

async def retrieve_related_entities(
    db: AsyncSession, entity_ids: List[str], max_hops: Optional[int] = None,
) -> List[Relationship]:
    """
    Breadth-first expansion from seed entities, treating edges as undirected for
    recall. Returns every Relationship touched within `max_hops`.
    """
    max_hops = max_hops if max_hops is not None else settings.GRAPH_MAX_HOPS
    if not entity_ids:
        return []

    visited: Set[str] = set(entity_ids)
    frontier: Set[str] = set(entity_ids)
    edges: Dict[str, Relationship] = {}

    for _ in range(max_hops):
        if not frontier:
            break
        rows = (await db.execute(
            select(Relationship).where(
                or_(
                    Relationship.source_entity_id.in_(frontier),
                    Relationship.target_entity_id.in_(frontier),
                )
            )
        )).scalars().all()

        next_frontier: Set[str] = set()
        for rel in rows:
            edges[rel.id] = rel
            for nid in (rel.source_entity_id, rel.target_entity_id):
                if nid not in visited:
                    visited.add(nid)
                    next_frontier.add(nid)
        frontier = next_frontier

    return list(edges.values())


# ── Main retrieval entry point ───────────────────────────

async def retrieve_relationship_context(
    db: AsyncSession, query: str, top_k: Optional[int] = None,
) -> List[Dict]:
    """
    Return graph-derived evidence chunks for a query.

    Each chunk:
      {
        "id": "graph:<rel_id>", "text": "Dr. X teaches Artificial Intelligence.",
        "document_id": <source doc or "">, "search_type": "graph",
        "score": <0-1 relevance>, "trust_score": 0.6,
        "reasoning": {source, relation, target, hop},   # for explainable answers (Phase 8)
        ...
      }
    Empty list if graph is empty or no seed entity matches (safe no-op).
    """
    top_k = top_k or settings.GRAPH_MAX_CONTEXT_CHUNKS

    seeds = await find_entities_by_name(db, query)
    if not seeds:
        return []

    seed_ids = [e.id for e, _ in seeds]
    seed_score = {e.id: s for e, s in seeds}
    edges = await retrieve_related_entities(db, seed_ids)
    if not edges:
        return []

    # Resolve all entity ids referenced by the edges in one query.
    ent_ids = {e.id for e, _ in seeds}
    for rel in edges:
        ent_ids.add(rel.source_entity_id)
        ent_ids.add(rel.target_entity_id)
    ent_map: Dict[str, Entity] = {
        e.id: e for e in (await db.execute(
            select(Entity).where(Entity.id.in_(ent_ids))
        )).scalars().all()
    }

    chunks: List[Dict] = []
    for rel in edges:
        src = ent_map.get(rel.source_entity_id)
        tgt = ent_map.get(rel.target_entity_id)
        if not src or not tgt:
            continue
        phrase = _REL_PHRASES.get(rel.relationship_type, rel.relationship_type.replace("_", " "))
        text = f"{src.name} {phrase} {tgt.name}."

        # Relevance = edge confidence, boosted when an endpoint is a query seed.
        anchor = max(seed_score.get(rel.source_entity_id, 0.0),
                     seed_score.get(rel.target_entity_id, 0.0))
        relevance = round(min(1.0, 0.5 * (rel.confidence or 0.5) + 0.5 * anchor), 4)

        chunks.append({
            "id": f"graph:{rel.id}",
            "text": text,
            "document_id": rel.source_document or "",
            "filename": "Knowledge Graph",
            "source_url": "",
            "category": src.type,
            "chunk_index": 0,
            "score": relevance,
            "trust_score": 0.6,          # below the 0.7 boost tier — competes on relevance
            "source_type": "graph",
            "search_type": "graph",
            "reasoning": {
                "source": src.name,
                "relation": phrase,
                "target": tgt.name,
                "confidence": round(rel.confidence or 0.5, 3),
            },
        })

    chunks.sort(key=lambda c: c["score"], reverse=True)
    logger.info(f"Graph retrieval: {len(seeds)} seeds → {len(chunks)} relationship facts")
    return chunks[:top_k]


# ── Query expansion ──────────────────────────────────────

async def expand_query_with_graph(db: AsyncSession, query: str) -> List[str]:
    """
    Return related entity names to enrich the retrieval query.

    Example: "highest package" → seeds match 'placement'/'company' entities, whose
    neighbours ('Career Development Cell', recruiter names, 'CTC') are returned and
    appended to the search query for better recall.
    """
    seeds = await find_entities_by_name(db, query)
    if not seeds:
        return []

    seed_ids = [e.id for e, _ in seeds]
    edges = await retrieve_related_entities(db, seed_ids, max_hops=1)

    related_ids: Set[str] = set()
    for rel in edges:
        related_ids.add(rel.source_entity_id)
        related_ids.add(rel.target_entity_id)
    related_ids.difference_update(seed_ids)

    if not related_ids:
        return [e.name for e, _ in seeds]

    names = [e.name for e in (await db.execute(
        select(Entity).where(Entity.id.in_(related_ids))
    )).scalars().all()]

    # Seeds first (most relevant), then neighbours; dedupe preserving order.
    ordered = [e.name for e, _ in seeds] + names
    seen: Set[str] = set()
    out: List[str] = []
    for n in ordered:
        if n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out[:12]
