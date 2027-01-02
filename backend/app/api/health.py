"""
System health checks.
Validates connections to PostgreSQL, Redis, Ollama, and Langfuse.
"""

import time
import logging
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
import httpx

from app.config import get_settings
from app.models.database import get_db
from app.models.schemas import HealthResponse

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(prefix="/api/health", tags=["System"])

START_TIME = time.time()


@router.api_route("/ping", methods=["GET", "HEAD"])
async def ping_health():
    """Lightweight keep-alive endpoint for Render anti-sleep & uptime monitors.

    Returns 200 OK immediately without waking Groq/Ollama or holding DB sessions.
    """
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "uptime_seconds": round(time.time() - START_TIME, 1),
    }


@router.get("/", response_model=HealthResponse)
@router.get("", response_model=HealthResponse, include_in_schema=False)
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
    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        status_dict["database"] = "ok"
        db_ok = True
    except Exception as e:
        try:
            await db.rollback()
        except Exception:
            pass
        status_dict["database"] = f"error: {e} (in-memory fallback active)"
        status_dict["status"] = "degraded"

    # 2. pgvector Check
    if db_ok:
        try:
            res = await db.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector'"))
            if res.scalar():
                status_dict["pgvector"] = "ok"
            else:
                status_dict["pgvector"] = "missing extension"
                status_dict["status"] = "degraded"
        except Exception:
            try:
                await db.rollback()
            except Exception:
                pass
            status_dict["pgvector"] = "error"
    else:
        status_dict["pgvector"] = "unavailable (seed fallback active)"

    # 3. Redis Check (optional optimization layer; PG remains authoritative)
    try:
        from app.services.memory import get_redis
        redis_client = await get_redis()
        if redis_client:
            await redis_client.ping()
            status_dict["redis"] = "ok"
        else:
            status_dict["redis"] = "unavailable (postgresql fallback active)"
    except Exception as e:
        status_dict["redis"] = f"unavailable ({e})"

    # 4. LLM & Embeddings Check
    # [OLLAMA — DISABLED FOR LLM GENERATION]
    # Primary LLM generation is handled by Groq Cloud API.
    # Ollama is optional for vector embeddings; hybrid keyword+metadata+rerank fallback remains active.
    try:
        from app.services.llm_service import check_ollama_health
        groq_ok = await check_ollama_health()
        status_dict["ollama"] = "ok (groq)" if groq_ok else "groq unreachable"
        if not groq_ok:
            status_dict["status"] = "degraded"
    except Exception as e:
        status_dict["ollama"] = f"groq error: {e}"
        status_dict["status"] = "degraded"

    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
            if response.status_code == 200:
                models = [m["name"] for m in response.json().get("models", [])]
                has_emb = any(settings.EMBEDDING_MODEL in m for m in models)
                status_dict["embedding_model"] = "ok" if has_emb else f"missing {settings.EMBEDDING_MODEL} (keyword fallback active)"
            else:
                status_dict["embedding_model"] = "keyword-fallback (ollama error)"
    except Exception:
        status_dict["embedding_model"] = "keyword-fallback (no ollama)"

    return HealthResponse(**status_dict)
