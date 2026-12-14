"""
Hybrid caching service for LLM queries.
L1: Redis (exact string match, extremely fast)
L2: PostgreSQL Semantic Cache (vector-based semantic match)
"""

import json
import hashlib
import logging
from typing import Optional
import redis.asyncio as redis
from redis.asyncio import Redis
from sqlalchemy import select, text
import re

def _cache_key(question: str) -> str:
    """Generate the Redis cache key from a normalised question string."""
    normalized = _normalise_question(question)
    h = hashlib.sha256(normalized.encode()).hexdigest()[:16]
    return f"mits:chat:{h}"

from app.config import get_settings
from app.models.database import async_session, SemanticCache
from app.services.embeddings import generate_embedding

logger = logging.getLogger(__name__)
settings = get_settings()

# Global Redis client (type‑hinted with the concrete Redis class)
_redis_client: Optional[Redis] = None


async def get_redis() -> Optional[Redis]:
    global _redis_client
    if _redis_client is None:
        try:
            # Create the client and await a ping to verify connectivity.
            # NOTE: this is the async redis client — ping() returns a coroutine
            # and MUST be awaited, otherwise connectivity is never actually checked.
            client = redis.from_url(settings.REDIS_URL, decode_responses=True)
            await client.ping()
            _redis_client = client
            logger.info("Redis connection established")
        except Exception as e:
            logger.warning(f"Redis unavailable, caching disabled: {e}")
            _redis_client = None
    return _redis_client


def _normalise_question(question: str) -> str:
    """Return a deterministic, punctuation‑free, lower‑cased version of the query.
    This removes commas, question marks, extra spaces, etc., so that
    "Tell me about MITS?", "tell me about mits" and "Can you let me know about MITS" all produce the same cache key.
    """
    q = question.lower()
    # Remove any character that is not a word character or whitespace
    q = re.sub(r"[^\w\s]", "", q)
    # Collapse multiple spaces into a single space and strip ends
    q = re.sub(r"\s+", " ", q).strip()
    return q


async def get_cached_response(question: str) -> Optional[dict]:
    # --- L1 Cache: Redis Exact Match ---
    client = await get_redis()
    if client:
        try:
            data = await client.get(_cache_key(question))
            if data:
                logger.info("L1 Cache Hit (Redis Exact Match)")
                return json.loads(data)
        except Exception as e:
            logger.warning(f"Redis read error: {e}")

    # --- L2 Cache: PostgreSQL Semantic Match ---
    try:
        query_embedding = await generate_embedding(question)
        async with async_session() as session:
            # We use pgvector cosine distance (<=>). We want similarity > threshold, so distance < (1 - threshold)
            # A typical cosine distance threshold for strong semantic similarity with nomic-embed-text
            threshold_distance = 0.10 # This means roughly > 0.90 cosine similarity
            
            # Fetch the closest match and its distance
            stmt = select(
                SemanticCache, 
                SemanticCache.embedding.cosine_distance(query_embedding).label("distance")
            ).order_by(
                SemanticCache.embedding.cosine_distance(query_embedding)
            ).limit(1)
            
            result = await session.execute(stmt)
            row = result.first()
            
            if row:
                best_match, distance = row
                if distance < threshold_distance:
                    logger.info(f"L2 Cache Hit (Semantic Match) with distance {distance:.4f}")
                    return best_match.response
    except Exception as e:
        logger.warning(f"Semantic cache read error: {e}")
        
    return None


async def set_cached_response(question: str, response: dict):
    # --- L1 Cache: Redis Exact Match ---
    client = await get_redis()
    if client:
        try:
            await client.setex(
                _cache_key(question),
                settings.CACHE_TTL,
                json.dumps(response, ensure_ascii=False),
            )
        except Exception as e:
            logger.warning(f"Redis write error: {e}")
            
    # --- L2 Cache: PostgreSQL Semantic Match ---
    try:
        query_embedding = await generate_embedding(question)
        async with async_session() as session:
            new_cache = SemanticCache(
                query=question,
                embedding=query_embedding,
                response=response
            )
            session.add(new_cache)
            await session.commit()
    except Exception as e:
        logger.warning(f"Semantic cache write error: {e}")


async def invalidate_cache():
    # Invalidate Redis
    client = await get_redis()
    if client:
        try:
            keys = []
            async for key in client.scan_iter("mits:chat:*"):
                keys.append(key)
            if keys:
                await client.delete(*keys)
                logger.info(f"Invalidated {len(keys)} Redis cache entries")
        except Exception as e:
            logger.warning(f"Cache invalidation error: {e}")
            
    # Invalidate Semantic Cache
    try:
        async with async_session() as session:
            await session.execute(text("TRUNCATE TABLE semantic_cache"))
            await session.commit()
            logger.info("Invalidated Semantic Cache table")
    except Exception as e:
        logger.warning(f"Semantic cache invalidation error: {e}")


async def invalidate_cached_response(question: str, db=None):
    """Evict a specific question from both L1 Redis cache and L2 SemanticCache."""
    if not question:
        return
    client = await get_redis()
    if client:
        try:
            key = _cache_key(question)
            await client.delete(key)
            logger.info(f"Evicted L1 Redis cache for question: '{question[:60]}'")
        except Exception as e:
            logger.warning(f"L1 cache eviction error: {e}")

    norm = _normalise_question(question)
    try:
        if db is not None:
            await db.execute(
                text("DELETE FROM semantic_cache WHERE LOWER(question) = :q"),
                {"q": norm},
            )
        else:
            async with async_session() as session:
                await session.execute(
                    text("DELETE FROM semantic_cache WHERE LOWER(question) = :q"),
                    {"q": norm},
                )
                await session.commit()
    except Exception as e:
        logger.warning(f"L2 semantic cache eviction error: {e}")
