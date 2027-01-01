"""
Knowledge-Graph Admin API (Phase 7).

Powers the "Knowledge Graph Analytics" dashboard section and the relationship
explorer. All endpoints require the existing admin JWT (reuses get_current_admin).
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException
from sqlalchemy import select, func, text, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import get_db, Entity, Relationship, GraphExtractionLog
from app.api.admin import get_current_admin
from app.services.fallback_store import is_db_connection_error
from app.services.graph_maintenance import (
    consistency_check, find_duplicate_candidates,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/graph", tags=["Knowledge Graph"])


@router.get("/stats")
async def graph_stats(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Headline metrics + breakdowns + 14-day entity growth + health score."""
    try:
        report = await consistency_check(db)

        by_type = (await db.execute(
            select(Entity.type, func.count(Entity.id)).group_by(Entity.type)
            .order_by(func.count(Entity.id).desc())
        )).all()
        rels_by_type = (await db.execute(
            select(Relationship.relationship_type, func.count(Relationship.id))
            .group_by(Relationship.relationship_type)
            .order_by(func.count(Relationship.id).desc())
        )).all()

        growth = (await db.execute(text("""
            SELECT DATE(created_at) AS day, COUNT(*) AS count
            FROM kg_entities
            WHERE created_at >= NOW() - INTERVAL '14 days'
            GROUP BY DATE(created_at)
            ORDER BY day ASC
        """))).all()

        return {
            **report,
            "entities_by_type": [{"type": t or "unknown", "count": c} for t, c in by_type],
            "relationships_by_type": [{"type": t, "count": c} for t, c in rels_by_type],
            "entity_growth": [{"date": str(d), "count": c} for d, c in growth],
        }
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return {
            "entities": 0,
            "relationships": 0,
            "orphan_entities": 0,
            "failed_extractions": 0,
            "health_score": 0,
            "entities_by_type": [],
            "relationships_by_type": [],
            "entity_growth": [],
        }


@router.get("/top-entities")
async def top_entities(
    limit: int = 15,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Most-connected entities (degree = #incoming + #outgoing edges)."""
    try:
        rows = (await db.execute(
            text("""
                SELECT e.id, e.name, e.type, e.mention_count,
                       (SELECT COUNT(*) FROM kg_relationships r
                        WHERE r.source_entity_id = e.id OR r.target_entity_id = e.id) AS degree
                FROM kg_entities e
                ORDER BY degree DESC, e.mention_count DESC
                LIMIT :lim
            """),
            {"lim": limit},
        )).mappings().all()
        return [dict(r) for r in rows]
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return []


@router.get("/duplicates")
async def duplicate_candidates(
    threshold: float = 0.8,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Same-type, trigram-similar entity pairs that are candidates for merging."""
    try:
        return await find_duplicate_candidates(db, threshold=threshold, limit=limit)
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return []


@router.get("/failed-extractions")
async def failed_extractions(
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Recent chunks the extractor could not process (for debugging ingestion)."""
    try:
        rows = (await db.execute(
            select(GraphExtractionLog)
            .where(GraphExtractionLog.status == "failed")
            .order_by(GraphExtractionLog.created_at.desc())
            .limit(limit)
        )).scalars().all()
        return [
            {
                "id": r.id,
                "chunk_id": r.chunk_id,
                "document_id": r.document_id,
                "model_used": r.model_used,
                "error": r.error,
                "created_at": r.created_at,
            }
            for r in rows
        ]
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return []


@router.get("/search")
async def search_entities(
    q: str,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Name search for the relationship explorer (ILIKE on name + canonical_name)."""
    if not q or len(q.strip()) < 2:
        return []
    like = f"%{q.strip()}%"
    try:
        rows = (await db.execute(
            select(Entity)
            .where(or_(Entity.name.ilike(like), Entity.canonical_name.ilike(like)))
            .order_by(Entity.mention_count.desc())
            .limit(limit)
        )).scalars().all()
        return [
            {"id": e.id, "name": e.name, "type": e.type, "mention_count": e.mention_count}
            for e in rows
        ]
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return []


@router.get("/entity/{entity_id}")
async def entity_detail(
    entity_id: str,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Entity + its relationships (both directions) — the relationship explorer view."""
    entity = await db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(404, "Entity not found")

    edges = (await db.execute(
        select(Relationship).where(
            or_(Relationship.source_entity_id == entity_id,
                Relationship.target_entity_id == entity_id)
        )
    )).scalars().all()

    neighbor_ids = {
        (e.target_entity_id if e.source_entity_id == entity_id else e.source_entity_id)
        for e in edges
    }
    neighbors = {
        e.id: e for e in (await db.execute(
            select(Entity).where(Entity.id.in_(neighbor_ids or {""}))
        )).scalars().all()
    }

    relationships = []
    for e in edges:
        outgoing = e.source_entity_id == entity_id
        other_id = e.target_entity_id if outgoing else e.source_entity_id
        other = neighbors.get(other_id)
        relationships.append({
            "id": e.id,
            "direction": "outgoing" if outgoing else "incoming",
            "relationship_type": e.relationship_type,
            "confidence": round(e.confidence or 0.0, 3),
            "neighbor": {
                "id": other_id,
                "name": other.name if other else "(unknown)",
                "type": other.type if other else None,
            },
        })

    return {
        "id": entity.id,
        "name": entity.name,
        "type": entity.type,
        "canonical_name": entity.canonical_name,
        "aliases": entity.aliases or [],
        "mention_count": entity.mention_count,
        "degree": len(edges),
        "relationships": relationships,
    }


@router.post("/maintenance")
async def trigger_maintenance(
    background_tasks: BackgroundTasks,
    delete_orphans: bool = False,
    admin: str = Depends(get_current_admin),
):
    """
    Run graph maintenance now. Prefers Celery; falls back to a FastAPI background
    task if no broker/worker is reachable, so the button always works.
    """
    from app.celery_app import graph_maintenance_task
    try:
        graph_maintenance_task.delay(delete_orphans)
        return {"status": "queued", "runner": "celery",
                "message": "Maintenance queued on Celery."}
    except Exception as e:
        logger.warning(f"Celery unavailable, running maintenance inline: {e}")

        async def _inline():
            from app.models.database import async_session
            from app.services.graph_maintenance import run_nightly_maintenance
            async with async_session() as db:
                await run_nightly_maintenance(db, delete_orphan_singletons=delete_orphans)

        background_tasks.add_task(_inline)
        return {"status": "started", "runner": "background",
                "message": "Maintenance started in a background task."}
