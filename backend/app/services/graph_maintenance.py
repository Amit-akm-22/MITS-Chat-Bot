"""
Knowledge-Graph Maintenance Jobs.

Run nightly (Celery beat / cron) to keep the graph clean and healthy:

  - deduplicate_entities   — merge near-duplicate nodes the extractor missed
  - cleanup_relationships  — prune self-loops and weak, single-mention edges
  - detect_orphans         — find/remove disconnected nodes
  - refresh_embeddings     — backfill canonical-name embeddings
  - consistency_check      — metrics + a 0-100 graph health score

`run_nightly_maintenance` orchestrates all of the above and returns a report.
All heavy lifting is plain SQL over Postgres (no Neo4j); `compute_health_score`
is a pure function so it can be unit-tested without a database.
"""

import logging
from typing import Dict, List, Optional

from sqlalchemy import select, func, text, or_, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.database import Entity, Relationship, GraphExtractionLog
from app.services.embeddings import generate_embeddings_batch

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Health score (pure) ──────────────────────────────────

def compute_health_score(
    total_entities: int,
    total_relationships: int,
    orphan_count: int,
    duplicate_candidates: int,
    failed_extractions: int,
    total_extractions: int,
) -> float:
    """
    A 0-100 score summarising graph quality. Pure / deterministic.

    Penalises (each capped) three independent quality signals:
      - orphan ratio        (nodes with no edges)
      - duplicate ratio     (unmerged near-duplicate nodes)
      - extraction failures (chunks the LLM couldn't parse)

    An empty graph scores 0 (nothing built yet). A fully-connected, dedup-clean,
    failure-free graph scores 100.
    """
    if total_entities <= 0:
        return 0.0

    orphan_ratio = orphan_count / total_entities
    dup_ratio = duplicate_candidates / total_entities
    fail_ratio = (failed_extractions / total_extractions) if total_extractions > 0 else 0.0

    # Connectivity bonus: a graph with edges is healthier than a pile of nodes.
    connectivity = min(1.0, total_relationships / total_entities)  # ~edges per node

    score = 100.0
    score -= min(35.0, orphan_ratio * 100.0)        # up to -35 for orphans
    score -= min(30.0, dup_ratio * 200.0)           # up to -30 for duplicates
    score -= min(25.0, fail_ratio * 100.0)          # up to -25 for failures
    score -= (1.0 - connectivity) * 10.0            # up to -10 for sparse linking
    return round(max(0.0, min(100.0, score)), 1)


# ── Duplicate detection ──────────────────────────────────

async def find_duplicate_candidates(
    db: AsyncSession, threshold: float = 0.8, limit: int = 100,
) -> List[Dict]:
    """
    Same-type entity pairs whose canonical names are trigram-similar above
    `threshold`. Uses the pg_trgm GIN index on canonical_name.
    """
    rows = (await db.execute(
        text("""
            SELECT a.id AS a_id, a.name AS a_name, a.mention_count AS a_mc,
                   b.id AS b_id, b.name AS b_name, b.mention_count AS b_mc,
                   a.type AS type,
                   similarity(a.canonical_name, b.canonical_name) AS sim
            FROM kg_entities a
            JOIN kg_entities b
              ON a.type = b.type
             AND a.id < b.id
             AND a.canonical_name % b.canonical_name
            WHERE similarity(a.canonical_name, b.canonical_name) >= :th
            ORDER BY sim DESC
            LIMIT :lim
        """),
        {"th": threshold, "lim": limit},
    )).mappings().all()

    return [
        {
            "type": r["type"],
            "similarity": round(float(r["sim"]), 3),
            "keep": {"id": r["a_id"], "name": r["a_name"], "mentions": r["a_mc"]}
                    if r["a_mc"] >= r["b_mc"] else
                    {"id": r["b_id"], "name": r["b_name"], "mentions": r["b_mc"]},
            "drop": {"id": r["b_id"], "name": r["b_name"], "mentions": r["b_mc"]}
                    if r["a_mc"] >= r["b_mc"] else
                    {"id": r["a_id"], "name": r["a_name"], "mentions": r["a_mc"]},
        }
        for r in rows
    ]


async def _repoint_relationships(db: AsyncSession, drop_id: str, keep_id: str) -> None:
    """Move all edges from drop_id onto keep_id, dissolving any duplicate edges."""
    edges = (await db.execute(
        select(Relationship).where(
            or_(Relationship.source_entity_id == drop_id,
                Relationship.target_entity_id == drop_id)
        )
    )).scalars().all()

    for rel in edges:
        new_src = keep_id if rel.source_entity_id == drop_id else rel.source_entity_id
        new_tgt = keep_id if rel.target_entity_id == drop_id else rel.target_entity_id

        if new_src == new_tgt:
            await db.delete(rel)          # would become a self-loop
            continue

        # If the repointed edge already exists on keep_id, merge into it.
        dup = (await db.execute(
            select(Relationship).where(
                Relationship.source_entity_id == new_src,
                Relationship.target_entity_id == new_tgt,
                Relationship.relationship_type == rel.relationship_type,
                Relationship.id != rel.id,
            )
        )).scalar_one_or_none()

        if dup:
            dup.mention_count = (dup.mention_count or 1) + (rel.mention_count or 1)
            dup.confidence = max(dup.confidence or 0.0, rel.confidence or 0.0)
            await db.delete(rel)
        else:
            rel.source_entity_id = new_src
            rel.target_entity_id = new_tgt
            try:
                async with db.begin_nested():
                    await db.flush()
            except IntegrityError:
                await db.delete(rel)      # raced into a duplicate; drop it


async def deduplicate_entities(
    db: AsyncSession, threshold: float = 0.92, max_merges: int = 200,
) -> int:
    """
    Merge high-confidence duplicate nodes the extractor failed to unify.

    Conservative by default (threshold 0.92) — only near-identical names merge.
    Returns the number of entities merged away.
    """
    candidates = await find_duplicate_candidates(db, threshold=threshold, limit=max_merges)
    merged = 0
    merged_ids: set = set()

    for pair in candidates:
        keep_id, drop_id = pair["keep"]["id"], pair["drop"]["id"]
        # Skip if either node was already consumed by an earlier merge this run.
        if keep_id in merged_ids or drop_id in merged_ids:
            continue

        keep = await db.get(Entity, keep_id)
        drop = await db.get(Entity, drop_id)
        if not keep or not drop:
            continue

        await _repoint_relationships(db, drop_id, keep_id)

        # Merge aliases + mention counts onto the surviving node.
        aliases = list(keep.aliases or [])
        for a in (drop.aliases or []) + [drop.name]:
            if a and a not in aliases:
                aliases.append(a)
        keep.aliases = aliases
        keep.mention_count = (keep.mention_count or 1) + (drop.mention_count or 1)

        await db.delete(drop)
        await db.flush()
        merged_ids.add(drop_id)
        merged += 1

    logger.info(f"Entity dedup: merged {merged} duplicate node(s)")
    return merged


# ── Relationship cleanup ─────────────────────────────────

async def cleanup_relationships(db: AsyncSession, min_confidence: float = 0.2) -> int:
    """Delete self-loops and weak single-mention edges. Returns rows removed."""
    res = await db.execute(
        delete(Relationship).where(
            or_(
                Relationship.source_entity_id == Relationship.target_entity_id,
                (Relationship.confidence < min_confidence) & (Relationship.mention_count <= 1),
            )
        )
    )
    removed = res.rowcount or 0
    logger.info(f"Relationship cleanup: removed {removed} weak/self edge(s)")
    return removed


# ── Orphan detection ─────────────────────────────────────

async def detect_orphans(db: AsyncSession, delete_singletons: bool = False) -> Dict:
    """
    Find entities with no relationships. Optionally delete single-mention orphans
    (almost always extraction noise). Returns counts.
    """
    linked = select(Relationship.source_entity_id).union(
        select(Relationship.target_entity_id)
    ).subquery()

    orphan_q = select(Entity).where(Entity.id.not_in(select(linked.c.source_entity_id)))
    orphans = (await db.execute(orphan_q)).scalars().all()
    orphan_count = len(orphans)

    deleted = 0
    if delete_singletons:
        for o in orphans:
            if (o.mention_count or 1) <= 1:
                await db.delete(o)
                deleted += 1
        if deleted:
            await db.flush()

    logger.info(f"Orphan detection: {orphan_count} orphan(s), deleted {deleted}")
    return {"orphan_count": orphan_count, "deleted": deleted}


# ── Embedding refresh ────────────────────────────────────

async def refresh_embeddings(db: AsyncSession, limit: int = 500) -> int:
    """Backfill canonical-name embeddings for entities missing them."""
    entities = (await db.execute(
        select(Entity).where(Entity.embedding.is_(None)).limit(limit)
    )).scalars().all()
    if not entities:
        return 0

    names = [e.name or e.canonical_name for e in entities]
    embeddings = await generate_embeddings_batch(names)
    for ent, emb in zip(entities, embeddings):
        ent.embedding = emb.tolist() if hasattr(emb, "tolist") else list(emb)
    await db.flush()
    logger.info(f"Embedding refresh: embedded {len(entities)} entit(y/ies)")
    return len(entities)


# ── Consistency check + report ───────────────────────────

async def consistency_check(db: AsyncSession) -> Dict:
    """Gather graph metrics and compute the health score (no mutations)."""
    total_entities = (await db.execute(select(func.count(Entity.id)))).scalar() or 0
    total_rels = (await db.execute(select(func.count(Relationship.id)))).scalar() or 0

    failed = (await db.execute(
        select(func.count(GraphExtractionLog.id)).where(GraphExtractionLog.status == "failed")
    )).scalar() or 0
    total_logs = (await db.execute(select(func.count(GraphExtractionLog.id)))).scalar() or 0

    orphans = await detect_orphans(db, delete_singletons=False)
    dup_count = len(await find_duplicate_candidates(db, threshold=0.8, limit=500))

    health = compute_health_score(
        total_entities=total_entities,
        total_relationships=total_rels,
        orphan_count=orphans["orphan_count"],
        duplicate_candidates=dup_count,
        failed_extractions=failed,
        total_extractions=total_logs,
    )

    return {
        "total_entities": total_entities,
        "total_relationships": total_rels,
        "orphan_count": orphans["orphan_count"],
        "duplicate_candidates": dup_count,
        "failed_extractions": failed,
        "total_extractions": total_logs,
        "health_score": health,
    }


async def run_nightly_maintenance(
    db: AsyncSession, *, delete_orphan_singletons: bool = False,
) -> Dict:
    """Full nightly sweep. Commits once at the end. Returns a before/after report."""
    logger.info("Starting nightly knowledge-graph maintenance")

    merged = await deduplicate_entities(db)
    rels_removed = await cleanup_relationships(db)
    orphans = await detect_orphans(db, delete_singletons=delete_orphan_singletons)
    embedded = await refresh_embeddings(db)

    await db.commit()

    report = await consistency_check(db)
    report.update({
        "entities_merged": merged,
        "relationships_removed": rels_removed,
        "orphans_deleted": orphans["deleted"],
        "embeddings_refreshed": embedded,
    })
    logger.info(f"Maintenance complete: {report}")
    return report
