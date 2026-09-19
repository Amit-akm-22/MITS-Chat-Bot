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

    # 3. Redis Check
    try:
        from app.services.memory import _get_redis
        redis_client = await _get_redis()
        if redis_client:
            await redis_client.ping()
            status_dict["redis"] = "ok"
        else:
            status_dict["redis"] = "disconnected"
            status_dict["status"] = "degraded"
    except Exception as e:
        status_dict["redis"] = f"error: {e}"
        status_dict["status"] = "degraded"

    # 4. Ollama + Models Check
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
            if response.status_code == 200:
                models = [m["name"] for m in response.json().get("models", [])]
                
                # Check LLM
                has_llm = any(settings.OLLAMA_MODEL in m for m in models)
                status_dict["ollama"] = "ok" if has_llm else f"missing {settings.OLLAMA_MODEL}"
                
                # Check Embedding model
                has_emb = any(settings.EMBEDDING_MODEL in m for m in models)
                status_dict["embedding_model"] = "ok" if has_emb else f"missing {settings.EMBEDDING_MODEL}"
                
                if not has_llm or not has_emb:
                    status_dict["status"] = "degraded"
            else:
                status_dict["ollama"] = "error"
                status_dict["status"] = "degraded"
    except Exception as e:
        status_dict["ollama"] = "unreachable"
        status_dict["embedding_model"] = "unreachable"
        status_dict["status"] = "degraded"

    return HealthResponse(**status_dict)
