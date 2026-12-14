"""
Context-Safe Two-Tier Cache:
  L1 — Redis exact match (ultra-fast, <2ms)
  L2 — PostgreSQL SemanticCache HNSW semantic similarity match (<10ms)

Safety rules enforced against cache contamination:
  - NEVER reads or writes global semantic cache for context-dependent follow-up queries
    ("What is his email?", "How can I apply for it?", etc.).
  - NEVER reads or writes global semantic cache for personal/authenticated NbN queries,
    out-of-scope rejections, clarifications, or greetings.
  - Only caches canonical, standalone public MITS institutional Q&A.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Optional

import redis.asyncio as aioredis
from sqlalchemy import delete, text

from app.config import get_settings
from app.models.database import SemanticCache, async_session
from app.services.embeddings import generate_embedding

logger = logging.getLogger(__name__)
settings = get_settings()

_redis_client: Optional[aioredis.Redis] = None

CACHE_PREFIX = "mits:chat:"
NON_CACHEABLE_INTENTS = frozenset({
    "nbn_status",
    "nbn_auth_required",
    "greeting",
    "out_of_scope",
    "clarification",
    "personal_memory",
})


def _cache_key(question: str) -> str:
    normalized = " ".join(question.lower().strip().split())
    digest = hashlib.sha256(normalized.encode()).hexdigest()[:16]
    return f"{CACHE_PREFIX}{digest}"


async def get_redis() -> Optional[aioredis.Redis]:
    """Lazy-init async Redis connection (shared by rate limiter and L1 cache)."""
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = aioredis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            await _redis_client.ping()
        except Exception as e:
            logger.warning(f"Redis unavailable, running without L1 cache: {e}")
            _redis_client = None
    return _redis_client


async def get_cached_response(
    question: str,
    *,
    context_dependent: bool = False,
    is_personal: bool = False,
    cache_key_query: Optional[str] = None,
) -> Optional[dict]:
    """Check L1 Redis then L2 PostgreSQL SemanticCache safely.

    Always bypasses global cache when the query relies on prior conversation context
    or involves personal/authenticated NbN data.
    """
    if context_dependent or is_personal:
        return None

    lookup_query = (cache_key_query or question or "").strip()
    if not lookup_query:
        return None

    key = _cache_key(lookup_query)

    # Tier 1: L1 Redis exact match
    try:
        r = await get_redis()
        if r is not None:
            cached = await r.get(key)
            if cached:
                data = json.loads(cached)
                if (
                    not data.get("personal")
                    and not data.get("context_dependent")
                    and data.get("intent") not in NON_CACHEABLE_INTENTS
                ):
                    logger.info(f"⚡ Cache HIT (Redis L1): '{lookup_query[:50]}...'")
                    return data
    except Exception as e:
        logger.debug(f"Redis get error: {e}")

    # Tier 2: L2 PostgreSQL semantic similarity match
    try:
        query_emb = await generate_embedding(lookup_query)
        vec_str = "[" + ",".join(f"{x:.6f}" for x in query_emb) + "]"
        async with async_session() as db:
            sql = text(
                "SELECT id, response, (embedding <=> CAST(:vec AS vector)) AS distance "
                "FROM semantic_cache "
                "WHERE embedding IS NOT NULL "
                "  AND (embedding <=> CAST(:vec AS vector)) < 0.10 "
                "ORDER BY embedding <=> CAST(:vec AS vector) ASC "
                "LIMIT 1"
            )
            row = (await db.execute(sql, {"vec": vec_str})).fetchone()
            if row and row.response:
                resp = row.response
                if (
                    resp.get("personal")
                    or resp.get("context_dependent")
                    or resp.get("intent") in NON_CACHEABLE_INTENTS
                ):
                    return None
                logger.info(f"🧠 Cache HIT (PG Semantic L2, dist={row.distance:.4f}): '{lookup_query[:50]}...'")
                try:
                    r = await get_redis()
                    if r is not None:
                        await r.set(key, json.dumps(resp), ex=settings.CACHE_TTL)
                except Exception:
                    pass
                return resp
    except Exception as e:
        logger.debug(f"Semantic cache L2 check skipped: {e}")

    return None


async def set_cached_response(
    question: str,
    response: dict,
    *,
    context_dependent: bool = False,
    is_personal: bool = False,
    intent: Optional[str] = None,
    cache_key_query: Optional[str] = None,
) -> None:
    """Store standalone public Q&A into L1 Redis and L2 PostgreSQL SemanticCache safely."""
    resolved_intent = intent or response.get("intent")
    if (
        context_dependent
        or is_personal
        or response.get("personal")
        or response.get("context_dependent")
        or resolved_intent in NON_CACHEABLE_INTENTS
    ):
        return

    store_query = (cache_key_query or question or "").strip()
    if not store_query:
        return

    safe_payload = {**response, "personal": False, "context_dependent": False}
    key = _cache_key(store_query)

    # L1 Redis
    try:
        r = await get_redis()
        if r is not None:
            await r.set(key, json.dumps(safe_payload), ex=settings.CACHE_TTL)
    except Exception as e:
        logger.debug(f"Redis set error: {e}")

    # L2 PostgreSQL
    try:
        query_emb = await generate_embedding(store_query)
        async with async_session() as db:
            entry = SemanticCache(
                query=store_query,
                embedding=query_emb,
                response=safe_payload,
            )
            db.add(entry)
            await db.commit()
    except Exception as e:
        logger.debug(f"Semantic cache L2 write failed: {e}")


async def invalidate_cache() -> None:
    """Clear all cached chat responses across both Redis L1 and PostgreSQL L2."""
    try:
        r = await get_redis()
        if r is not None:
            keys = []
            async for key in r.scan_iter(f"{CACHE_PREFIX}*"):
                keys.append(key)
            if keys:
                await r.delete(*keys)
                logger.info(f"Invalidated {len(keys)} Redis L1 keys")
    except Exception as e:
        logger.warning(f"Redis cache invalidation error: {e}")

    try:
        async with async_session() as db:
            await db.execute(delete(SemanticCache))
            await db.commit()
            logger.info("Invalidated all PostgreSQL SemanticCache L2 entries")
    except Exception as e:
        logger.warning(f"PostgreSQL SemanticCache invalidation error: {e}")


async def invalidate_cached_response(question: str, db=None) -> None:
    """Evict a specific negatively-rated question from Redis L1 and PostgreSQL L2."""
    try:
        r = await get_redis()
        if r is not None:
            await r.delete(_cache_key(question))
    except Exception as e:
        logger.debug(f"Redis targeted eviction error: {e}")

    try:
        query_emb = await generate_embedding(question)
        vec_str = "[" + ",".join(f"{x:.6f}" for x in query_emb) + "]"
        delete_sql = text(
            "DELETE FROM semantic_cache "
            "WHERE (embedding <=> CAST(:vec AS vector)) < 0.08"
        )
        if db is not None:
            await db.execute(delete_sql, {"vec": vec_str})
        else:
            async with async_session() as session:
                await session.execute(delete_sql, {"vec": vec_str})
                await session.commit()
    except Exception as e:
        logger.debug(f"PG SemanticCache targeted eviction error: {e}")
