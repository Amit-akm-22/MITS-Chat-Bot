"""
MITS AI Chatbot — FastAPI Application Entry Point.

Production-ready RAG chatbot for Madhav Institute of Technology & Science.
Uses Ollama (Qwen 3B + 7B), pgvector (hybrid search), and LangGraph (orchestration).
"""

import asyncio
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



async def _background_warmup(app: FastAPI) -> None:
    """Initialize DB schema/checkpointer, run non-critical health checks & seed knowledge in background.

    Keeps FastAPI startup non-blocking so Render detects an open $PORT immediately (<1s),
    while giving cloud PostgreSQL (e.g. Neon) generous time for cold-start wake & DDL.
    """
    logger.info("🔄 Running background initialization & warm-up tasks...")

    from app.services.fallback_store import can_resolve_db_host, is_db_connection_error

    db_ready = False
    # 1. Check PostgreSQL + pgvector Connection & create missing tables
    try:
        if not await can_resolve_db_host(settings.postgres_psycopg_dsn):
            raise OSError("PostgreSQL hostname could not be resolved via DNS")
        await asyncio.wait_for(init_db(), timeout=60.0)
        db_ready = True
        logger.info("✅ PostgreSQL DB connected & pgvector initialized")
    except Exception as e:
        logger.error(f"❌ PostgreSQL connection/init failed ({type(e).__name__}): {e}")

    # 2. Column migration guard (safe IF NOT EXISTS)
    if db_ready:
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
            logger.warning(f"⚠️ Column migration warning (may already exist): {type(e).__name__}: {e}")

    # 3. Initialize LangGraph PostgreSQL Checkpointer Pool
    if db_ready:
        pg_pool = None
        try:
            from psycopg_pool import AsyncConnectionPool
            from psycopg.rows import dict_row
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
            from app.services.graph import set_graph_checkpointer

            pg_pool = AsyncConnectionPool(
                conninfo=settings.postgres_psycopg_dsn,
                min_size=1,
                max_size=min(6, settings.CHECKPOINTER_POOL_MAX_SIZE),
                open=False,
                kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            )
            await asyncio.wait_for(pg_pool.open(), timeout=25.0)
            checkpointer = AsyncPostgresSaver(pg_pool)
            await asyncio.wait_for(checkpointer.setup(), timeout=25.0)
            app.state.pg_pool = pg_pool
            app.state.checkpointer = checkpointer
            set_graph_checkpointer(checkpointer)
            logger.info("✅ LangGraph AsyncPostgresSaver checkpointer pool initialized")
        except Exception as e:
            if pg_pool is not None:
                try:
                    await pg_pool.close()
                except Exception:
                    pass
            app.state.pg_pool = None
            app.state.checkpointer = None
            logger.warning(f"⚠️ LangGraph AsyncPostgresSaver init skipped (using MemorySaver fallback): {type(e).__name__}: {e}")

    from app.services.llm_service import check_ollama_health
    try:
        ollama_ok = await asyncio.wait_for(check_ollama_health(), timeout=8.0)
        if ollama_ok:
            logger.info(f"✅ LLM API connected (Groq primary: {settings.GROQ_MODEL})")
        else:
            logger.warning("⚠️ LLM API health check failed (check GROQ_API_KEY).")
    except Exception as e:
        logger.warning(f"⚠️ LLM health check warning: {e}")

    from app.services.embeddings import check_embedding_model
    try:
        emb_ok = await asyncio.wait_for(check_embedding_model(), timeout=5.0)
        if emb_ok:
            logger.info(f"✅ Ollama embedding model ready: {settings.EMBEDDING_MODEL} ({settings.EMBEDDING_DIMENSION}d)")
        else:
            logger.info("ℹ️ Ollama embedding service not detected — keyword/metadata/person hybrid fallback active")
    except Exception as e:
        logger.info(f"ℹ️ Embedding check skipped ({e}) — keyword/metadata fallback active")

    import redis.asyncio as redis
    try:
        r = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2.0, socket_timeout=2.0)
        await r.ping()
        logger.info(f"✅ Redis connected successfully")
        await r.close()
    except Exception as e:
        logger.info(f"ℹ️ Redis unavailable ({e}) — PostgreSQL/in-memory fallback active")

    # Pre-load reranker model only when cross-encoder is active (skip on low-RAM Render 512MB tier)
    if settings.cross_encoder_active:
        try:
            from app.services.reranker import get_reranker
            await asyncio.to_thread(get_reranker)
            logger.info("✅ Reranker model loaded (ms-marco-MiniLM-L-6-v2)")
        except Exception as e:
            logger.warning(f"⚠️ Reranker model failed to load: {e}")
    else:
        logger.info("ℹ️ Cross-encoder reranker disabled (lightweight lexical/RRF reranker active)")

    try:
        from app.services.observability import observability
        if observability.client:
            logger.info("✅ Langfuse observability connected")
        else:
            logger.info("ℹ️ Langfuse disabled (set LANGFUSE_ENABLED=true to enable)")
    except Exception as e:
        logger.error(f"❌ Langfuse connection error: {e}")

    # Auto-seed Golden Knowledge (idempotent)
    if db_ready:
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
            if is_db_connection_error(e):
                logger.warning(f"⚠️ Golden knowledge DB seed skipped (database unreachable: {e}); bundled fallback active")
            else:
                logger.error(f"❌ Golden knowledge seeding failed: {e}", exc_info=True)
    else:
        logger.info("ℹ️ Golden knowledge DB seed skipped (database unavailable); bundled fallback active")

    logger.info("✅ Background warm-up complete.")


async def _keep_alive_loop(target_url: str, interval_seconds: int) -> None:
    """Periodically ping the public health endpoint so Render stays warm."""
    import httpx

    sleep_secs = max(60, int(interval_seconds))
    logger.info(f"🫀 Keep-alive scheduler active: pinging {target_url} every {sleep_secs}s")
    async with httpx.AsyncClient(timeout=15.0) as client:
        while True:
            try:
                await asyncio.sleep(sleep_secs)
                resp = await client.get(target_url)
                logger.debug(f"🫀 Keep-alive ping {target_url} -> {resp.status_code}")
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Keep-alive ping warning for {target_url}: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    logger.info("="*50)
    logger.info(f"🚀 Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info("="*50)

    app.state.pg_pool = None
    app.state.checkpointer = None

    # Run DB setup, migrations, checkpointer & seeding asynchronously so Render $PORT binds immediately (<1s)
    warmup_task = asyncio.create_task(_background_warmup(app))
    logger.info("⚡ Port bind ready — background DB & warm-up running.")

    keep_alive_task = None
    keep_alive_url = settings.keep_alive_target_url if settings.KEEP_ALIVE_ENABLED else ""
    if keep_alive_url:
        keep_alive_task = asyncio.create_task(
            _keep_alive_loop(keep_alive_url, settings.KEEP_ALIVE_INTERVAL_SECONDS)
        )

    yield

    if not warmup_task.done():
        warmup_task.cancel()
    if keep_alive_task is not None and not keep_alive_task.done():
        keep_alive_task.cancel()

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
    import re
    logger.error(f"Unhandled error: {exc}", exc_info=True)
    response = JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred. Please try again."},
    )
    origin = request.headers.get("origin")
    origin_allowed = bool(
        origin
        and (
            origin in _cors_origins
            or (_cors_regex and re.fullmatch(_cors_regex, origin))
        )
    )
    if origin_allowed and origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, Accept, X-Guest-Token"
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


@app.api_route("/health", methods=["GET", "HEAD"], tags=["System"])
async def root_health_ping():
    """Root health alias for uptime monitors and Render keep-alive checks."""
    return await health.ping_health()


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
