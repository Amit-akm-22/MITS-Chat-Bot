"""
MITS AI Chatbot — FastAPI Application Entry Point.

Production-ready RAG chatbot for Madhav Institute of Technology & Science.
Uses Ollama (Qwen 3B + 7B), pgvector (hybrid search), and LangGraph (orchestration).
"""

import time
import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.core.logging_config import setup_logging
from app.models.database import init_db
from app.api import chat, documents, admin, health, graph_admin

settings = get_settings()
setup_logging(settings.LOG_LEVEL)
logger = logging.getLogger(__name__)


async def _background_warmup():
    """
    Run model preloading, warm-ups, DB migrations, and health checks
    asynchronously in the background so that Uvicorn binds to $PORT in <1s.
    This prevents Render port scan timeouts.
    """
    logger.info("🔄 Running background initialization and warm-up...")

    # 1. Groq / LLM check
    try:
        from app.services.llm_service import check_ollama_health
        groq_ok = await asyncio.wait_for(check_ollama_health(), timeout=10.0)
        if groq_ok:
            logger.info(f"✅ Groq LLM API connected and ready (Model: {settings.GROQ_MODEL})")
        else:
            logger.warning("⚠️ Groq LLM API health check returned False")
    except Exception as e:
        logger.warning(f"⚠️ LLM health check notice: {e}")

    # 2. Pre-load embedding model and warm up in thread to keep event loop responsive
    try:
        from app.services.embeddings import _get_model, generate_embedding
        await asyncio.to_thread(_get_model)
        await generate_embedding("warm up")
        logger.info(f"✅ Embedding model ready and warmed up ({settings.ST_MODEL}, {settings.EMBEDDING_DIMENSION}d)")
    except Exception as e:
        logger.warning(f"⚠️ Embedding warm-up notice: {e}")

    # 3. Pre-load reranker model in a thread
    try:
        from app.services.reranker import get_reranker
        await asyncio.to_thread(get_reranker)
        logger.info("✅ Reranker model loaded (ms-marco-MiniLM-L-6-v2)")
    except Exception as e:
        logger.warning(f"⚠️ Reranker model failed to load: {e}")

    # 4. Redis Check with strict timeout
    try:
        import redis.asyncio as redis
        r = redis.from_url(settings.REDIS_URL)
        await asyncio.wait_for(r.ping(), timeout=3.0)
        logger.info(f"✅ Redis connected successfully at {settings.REDIS_URL}")
        await r.close()
    except Exception as e:
        logger.info(f"ℹ️ Redis not available (in-memory fallback active): {e}")

    # 5. Celery Connection check with strict timeout
    try:
        from app.celery_app import celery_app
        def _check_celery():
            i = celery_app.control.inspect(timeout=2.0)
            return i.active() if i else None
        active = await asyncio.wait_for(asyncio.to_thread(_check_celery), timeout=3.0)
        if active:
            logger.info(f"✅ Celery workers connected: {list(active.keys())}")
        else:
            logger.info("ℹ️ No active Celery workers (tasks will be queued)")
    except Exception:
        logger.info("ℹ️ Celery worker check skipped")

    # 6. Initialize Langfuse
    try:
        from app.services.observability import observability
        if observability.client:
            logger.info("✅ Langfuse observability connected")
        else:
            logger.info("ℹ️ Langfuse disabled (set LANGFUSE_ENABLED=true to enable)")
    except Exception as e:
        logger.warning(f"⚠️ Langfuse notice: {e}")

    # 7. Column migration guard (with 10s timeout)
    async def _run_migration():
        async with engine.begin() as conn:
            await conn.execute(text(
                "ALTER TABLE document_chunks "
                "ADD COLUMN IF NOT EXISTS trust_score FLOAT NOT NULL DEFAULT 0.5"
            ))
            await conn.execute(text(
                "ALTER TABLE document_chunks "
                "ADD COLUMN IF NOT EXISTS source_type VARCHAR(30) NOT NULL DEFAULT 'web_crawl'"
            ))
            await conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_dc_source_type "
                "ON document_chunks (source_type)"
            ))

    try:
        from sqlalchemy import text
        from app.models.database import engine
        await asyncio.wait_for(_run_migration(), timeout=10.0)
        logger.info("✅ DB migration: trust_score & source_type columns ready")
    except Exception as e:
        logger.info(f"ℹ️ DB migration notice (columns/indices already present or timeout): {e}")

    # 8. Auto-seed Golden Knowledge (with timeout)
    async def _run_seed():
        from app.models.database import async_session
        from app.services.ingestion_pipeline import seed_golden_knowledge_from_files
        async with async_session() as db:
            return await seed_golden_knowledge_from_files(db)

    try:
        seeded = await asyncio.wait_for(_run_seed(), timeout=30.0)
        if seeded:
            logger.info(f"✅ Golden knowledge auto-seed complete: {seeded} chunks indexed")
        else:
            logger.info("ℹ️ Golden knowledge already present — skipping seed")
    except Exception as e:
        logger.warning(f"⚠️ Golden knowledge seed notice: {e}")

    logger.info("=" * 50)
    logger.info("✅ All background startup checks completed successfully!")
    logger.info("=" * 50)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    logger.info("=" * 50)
    logger.info(f"🚀 Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info("=" * 50)

    # 1. Quick DB init (creates tables/extensions if not exist)
    try:
        await asyncio.wait_for(init_db(), timeout=10.0)
        logger.info("✅ PostgreSQL DB connected & pgvector initialized")
    except Exception as e:
        logger.error(f"❌ PostgreSQL connection warning: {e}")

    # 2. Spawn background warmups so Uvicorn can immediately open port for Render!
    warmup_task = asyncio.create_task(_background_warmup())

    logger.info("⚡ Immediate startup complete — opening port for traffic")
    yield

    if not warmup_task.done():
        warmup_task.cancel()
    logger.info("Shutting down gracefully...")




app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Production AI assistant for MITS Gwalior — hybrid RAG with LangGraph orchestration",
    lifespan=lifespan,
)

# ── CORS ─────────────────────────────────────────────────
default_origins = [
    "https://chatbot.mitsgwalior.in",
    "http://localhost:3000",
    "http://localhost:3100",
    "http://localhost:5173",
]
if settings.CORS_ORIGINS:
    extra_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    default_origins.extend(extra_origins)

app.add_middleware(
    CORSMiddleware,
    allow_origins=default_origins,
    allow_origin_regex=r"^https?://.*(\.vercel\.app|localhost(:\d+)?)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=86400,
)

# ── Security Headers Middleware ──────────────────────────
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# ── Request timing middleware ────────────────────────────
@app.middleware("http")
async def add_timing_header(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    elapsed = round((time.time() - start) * 1000, 1)
    response.headers["X-Response-Time-Ms"] = str(elapsed)
    return response


# ── Global exception handler ────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled error: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred. Please try again."},
    )


# ── Register routers ────────────────────────────────────
app.include_router(chat.router)
app.include_router(documents.router)
app.include_router(admin.router)
app.include_router(graph_admin.router)
app.include_router(health.router)


# ── Root endpoint ────────────────────────────────────────
@app.get("/")
async def root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "architecture": "LangGraph + pgvector + Qwen2.5",
        "docs": "/docs",
    }
