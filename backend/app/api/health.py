"""
System health checks.
Validates connections to PostgreSQL, Redis, Groq, and Sentence-Transformers.
"""

import time
import asyncio
import logging
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from app.config import get_settings
from app.models.database import get_db
from app.models.schemas import HealthResponse

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(prefix="/api/health", tags=["System"])

START_TIME = time.time()


@router.get("/", response_model=HealthResponse)
async def check_health(db: AsyncSession = Depends(get_db)):
    """Comprehensive system health check."""
    status_dict = {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "database": "unknown",
        "pgvector": "unknown",
        "redis": "unknown",
        "ollama": "unknown",
        "embedding_model": "unknown",
    }

    # 1. Database Check
    try:
        await db.execute(text("SELECT 1"))
        status_dict["database"] = "ok"
    except Exception as e:
        status_dict["database"] = f"error: {e}"
        status_dict["status"] = "degraded"

    # 2. pgvector Check
    try:
        res = await db.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
        if res.scalar():
            status_dict["pgvector"] = "ok"
        else:
            status_dict["pgvector"] = "missing extension"
            status_dict["status"] = "degraded"
    except Exception:
        status_dict["pgvector"] = "error"

    # 3. Redis Check — optional, not critical (in-memory fallback is active)
    try:
        from app.services.memory import _get_redis
        redis_client = await asyncio.wait_for(_get_redis(), timeout=2.0)
        if redis_client:
            await asyncio.wait_for(redis_client.ping(), timeout=2.0)
            status_dict["redis"] = "ok"
        else:
            # Redis is optional — in-memory session fallback is active
            status_dict["redis"] = "disconnected (in-memory fallback active)"
    except Exception:
        status_dict["redis"] = "disconnected (in-memory fallback active)"
    # NOTE: Redis disconnected is NOT a degraded state — it's expected on Render free tier.

    # 4. Groq LLM Check
    try:
        from app.services.llm_service import check_ollama_health
        groq_ok = await asyncio.wait_for(check_ollama_health(), timeout=8.0)
        status_dict["ollama"] = "ok (groq)" if groq_ok else "groq unreachable"
        if not groq_ok:
            status_dict["status"] = "degraded"
    except Exception as e:
        status_dict["ollama"] = f"groq error: {e}"
        status_dict["status"] = "degraded"

    # 5. Embedding Model Check — sentence-transformers (not Ollama)
    # On Render we use sentence-transformers/all-mpnet-base-v2 locally.
    try:
        from app.services.embeddings import _get_model
        # Check if already cached (instant)
        cached = _get_model.cache_info().currsize > 0
        if cached:
            status_dict["embedding_model"] = f"ok ({settings.ST_MODEL})"
        else:
            # Model not yet loaded (still warming up in background) — not an error
            status_dict["embedding_model"] = "loading (warmup in progress)"
    except Exception as e:
        status_dict["embedding_model"] = f"error: {e}"
        status_dict["status"] = "degraded"

    return HealthResponse(**status_dict)

