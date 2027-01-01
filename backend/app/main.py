"""
MITS AI Chatbot — FastAPI Application Entry Point.

Production-ready RAG chatbot for Madhav Institute of Technology & Science.
Uses Ollama (Qwen 3B + 7B), pgvector (hybrid search), and LangGraph (orchestration).
"""

import time
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.core.logging_config import setup_logging
from app.models.database import init_db
from app.api import chat, documents, admin, health, graph_admin, nbn_auth, ragas_admin

settings = get_settings()
setup_logging(settings.LOG_LEVEL)
logger = logging.getLogger(__name__)



@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    logger.info("="*50)
    logger.info(f"🚀 Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info("="*50)

    # 1. Check PostgreSQL + pgvector Connection
    try:
        await init_db()
        logger.info("✅ PostgreSQL DB connected & pgvector initialized")
    except Exception as e:
        logger.error(f"❌ PostgreSQL connection failed: {e}")

    # 2. Check Ollama Connection
    from app.services.llm_service import check_ollama_health
    try:
        ollama_ok = await check_ollama_health()
        if ollama_ok:
            logger.info(f"✅ Ollama connected at {settings.OLLAMA_BASE_URL} (Primary: {settings.OLLAMA_MODEL}, Escalation: {settings.OLLAMA_ESCALATION_MODEL})")
        else:
            logger.warning(f"⚠️ Ollama connection failed! Make sure Ollama is running.")
    except Exception as e:
        logger.error(f"❌ Ollama connection error: {e}")

    # Check embedding model
    from app.services.embeddings import check_embedding_model, generate_embedding
    try:
        emb_ok = await check_embedding_model()
        if not emb_ok:
            logger.warning(f"⚠️ Embedding model {settings.EMBEDDING_MODEL} not found in Ollama!")
        else:
            logger.info(f"✅ Embedding model ready: {settings.EMBEDDING_MODEL} ({settings.EMBEDDING_DIMENSION}d)")
            # Warm‑up the embedding model to avoid lazy loading on first request
            try:
                await generate_embedding("warm up")
                logger.info("✅ Embedding model warmed up")
            except Exception as e:
                logger.warning(f"⚠️ Embedding warm‑up failed: {e}")
    except Exception as e:
        logger.error(f"❌ Embedding model error: {e}")

    # 3. Check Redis Connection
    import redis.asyncio as redis
    try:
        r = redis.from_url(settings.REDIS_URL)
        await r.ping()
        logger.info(f"✅ Redis connected successfully at {settings.REDIS_URL}")
        await r.close()
    except Exception as e:
        logger.error(f"❌ Redis connection failed: {e}")

    # 4. Check Celery Connection
    from app.celery_app import celery_app
    try:
        # Pinging Celery workers
        i = celery_app.control.inspect()
        active = i.active() if i else None
        if active:
            logger.info(f"✅ Celery workers connected: {list(active.keys())}")
        else:
            logger.warning("⚠️ No Celery workers found! Background tasks will be queued but not processed until a worker starts.")
    except Exception as e:
        logger.error(f"❌ Celery connection check failed: {e}")

    # Pre-load reranker model
    try:
        from app.services.reranker import get_reranker
        get_reranker()
        logger.info("✅ Reranker model loaded (ms-marco-MiniLM-L-6-v2)")
    except Exception as e:
        logger.warning(f"⚠️ Reranker model failed to load: {e}")

    # Initialize Langfuse
    try:
        from app.services.observability import observability
        if observability.client:
            logger.info("✅ Langfuse observability connected")
        else:
            logger.info("ℹ️ Langfuse disabled (set LANGFUSE_ENABLED=true to enable)")
    except Exception as e:
        logger.error(f"❌ Langfuse connection error: {e}")

    # ── Column migration guard ─────────────────────────────
    # Adds trust_score and source_type to existing document_chunks tables.
    # Safe to run repeatedly (IF NOT EXISTS).
    try:
        from sqlalchemy import text
        from app.models.database import engine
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
            await conn.execute(text(
                "ALTER TABLE document_chunks "
                "ADD COLUMN IF NOT EXISTS rl_reward FLOAT NOT NULL DEFAULT 1.0"
            ))
            await conn.execute(text(
                "ALTER TABLE document_chunks "
                "ADD COLUMN IF NOT EXISTS rl_positive_count INTEGER NOT NULL DEFAULT 0"
            ))
            await conn.execute(text(
                "ALTER TABLE document_chunks "
                "ADD COLUMN IF NOT EXISTS rl_negative_count INTEGER NOT NULL DEFAULT 0"
            ))
            await conn.execute(text(
                "ALTER TABLE chat_history "
                "ADD COLUMN IF NOT EXISTS conversation_id VARCHAR(36) "
                "REFERENCES conversations(id) ON DELETE SET NULL"
            ))
            await conn.execute(text(
                "ALTER TABLE chat_history "
                "ADD COLUMN IF NOT EXISTS user_id VARCHAR(255)"
            ))
            await conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_chat_history_conversation_id ON chat_history (conversation_id)"
            ))
            await conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_chat_history_user_id ON chat_history (user_id)"
            ))
        logger.info("✅ DB migration: trust_score, source_type & conversation columns ready")
    except Exception as e:
        logger.warning(f"⚠️ Column migration warning (may already exist): {e}")

    # ── Initialize LangGraph PostgreSQL Checkpointer Pool ───
    try:
        from psycopg_pool import AsyncConnectionPool
        from psycopg.rows import dict_row
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from app.services.graph import set_graph_checkpointer

        pg_pool = AsyncConnectionPool(
            conninfo=settings.postgres_psycopg_dsn,
            min_size=settings.CHECKPOINTER_POOL_MIN_SIZE,
            max_size=settings.CHECKPOINTER_POOL_MAX_SIZE,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await pg_pool.open()
        checkpointer = AsyncPostgresSaver(pg_pool)
        await checkpointer.setup()
        app.state.pg_pool = pg_pool
        app.state.checkpointer = checkpointer
        set_graph_checkpointer(checkpointer)
        logger.info("✅ LangGraph AsyncPostgresSaver checkpointer pool initialized")
    except Exception as e:
        app.state.pg_pool = None
        app.state.checkpointer = None
        logger.error(f"❌ LangGraph AsyncPostgresSaver init failed (will retry lazily): {e}")

    # ── Auto-seed Golden Knowledge ─────────────────────────
    # Seeds verified MITS knowledge on first startup. Idempotent — the single
    # implementation lives in ingestion_pipeline.seed_golden_knowledge_from_files
    # (shared by the seed script, the admin reseed endpoint, and full_ingest.py).
    try:
        from app.models.database import async_session
        from app.services.ingestion_pipeline import seed_golden_knowledge_from_files
        async with async_session() as db:
            seeded = await seed_golden_knowledge_from_files(db)
        if seeded:
            logger.info(f"✅ Golden knowledge auto-seed complete: {seeded} chunks indexed")
        else:
            logger.info("ℹ️ Golden knowledge already present — skipping seed")
    except Exception as e:
        logger.error(f"❌ Golden knowledge seeding failed: {e}", exc_info=True)

    logger.info("="*50)
    logger.info("✅ Startup checks complete. Application is ready.")
    logger.info("="*50)

    yield

    logger.info("Shutting down gracefully...")
    pg_pool = getattr(app.state, "pg_pool", None)
    if pg_pool is not None:
        try:
            await pg_pool.close()
            logger.info("✅ Closed LangGraph AsyncPostgresSaver connection pool")
        except Exception as e:
            logger.warning(f"⚠️ Pool close warning: {e}")
    try:
        from app.services.graph import close_graph_checkpointer
        await close_graph_checkpointer()
    except Exception:
        pass



app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Production AI assistant for MITS Gwalior — hybrid RAG with LangGraph orchestration",
    lifespan=lifespan,
)

# ── CORS ─────────────────────────────────────────────────
def _build_cors_config() -> tuple[list[str], str | None]:
    from urllib.parse import urlparse

    origins = {
        "https://chatbot.mitsgwalior.in",
        "http://localhost:3000",
        "http://localhost:3100",
        "http://localhost:5173",
    }
    wildcard = False
    if settings.CORS_ORIGINS:
        for raw in settings.CORS_ORIGINS.split(","):
            val = raw.strip().rstrip("/")
            if not val:
                continue
            if val == "*":
                wildcard = True
            else:
                origins.add(val)

    if settings.NBN_FRONTEND_REDIRECT:
        parsed = urlparse(settings.NBN_FRONTEND_REDIRECT.strip())
        if parsed.scheme and parsed.netloc:
            origins.add(f"{parsed.scheme}://{parsed.netloc}")

    regex = r"https?://.*" if wildcard else (settings.CORS_ORIGIN_REGEX.strip() or None)
    return sorted(origins), regex


_cors_origins, _cors_regex = _build_cors_config()

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_origin_regex=_cors_regex,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Guest-Token"],
    expose_headers=["X-Guest-Token", "X-Conversation-Id"],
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
    response = JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred. Please try again."},
    )
    origin = request.headers.get("origin")
    allowed_origins = [
        "https://chatbot.mitsgwalior.in",
        "http://localhost:3000",
        "http://localhost:3100",
        "http://localhost:5173",
    ]
    if origin in allowed_origins:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, Accept"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    return response


# ── Register routers ────────────────────────────────────
app.include_router(chat.router)
app.include_router(nbn_auth.router)
app.include_router(documents.router)
app.include_router(admin.router)
app.include_router(ragas_admin.router)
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
