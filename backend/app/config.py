"""
Application configuration using Pydantic Settings.
All secrets and environment-specific values are loaded from .env file.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import List
from pathlib import Path
import os


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────
    APP_NAME: str = "MITS AI Chatbot"
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    # ── Server ───────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    WORKERS: int = 4

    # ── Database (PostgreSQL + pgvector) ─────────────────
    DATABASE_URL: str = "postgresql+asyncpg://mits:mits_password@localhost:5432/mits_chatbot"

    # ── Redis ────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    CACHE_TTL: int = 3600  # 1 hour
    SESSION_MEMORY_TTL: int = 3600  # 1 hour session memory

    # ══════════════════════════════════════════════════════════════
    # [OLLAMA — EMBEDDINGS & LOCAL FALLBACK]
    # ──────────────────────────────────────────────────────────────
    # Ollama is running in the container (port 11434) and serves:
    #   - nomic-embed-text (768d) embeddings for pgvector vector search
    #
    # [OLLAMA LLM — DISABLED / COMMENTED OUT AS PRIMARY GENERATOR]
    # Originally, text answers and query rewriting were generated locally
    # using Qwen2.5 (3B / 7B) on Ollama.
    # We replaced the LLM generation with Groq Cloud API for ~300ms speed.
    # To revert text generation back to Ollama:
    #   1. Set Groq client to disabled or re-enable Ollama code blocks in:
    #      app/services/llm_service.py and app/services/query_rewriter.py
    #   2. Use OLLAMA_MODEL / OLLAMA_ESCALATION_MODEL below.
    # ══════════════════════════════════════════════════════════════
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:3b"
    OLLAMA_ESCALATION_MODEL: str = "qwen2.5:7b"
    OLLAMA_TIMEOUT: int = 120

    # ══════════════════════════════════════════════════════════════
    # [GROQ CLOUD API — ACTIVE LLM BACKEND]
    # ──────────────────────────────────────────────────────────────
    # Groq provides ultra-fast inference (~300 ms) via Cloud API.
    # - GROQ_MODEL: qwen/qwen3.8-27b (Fast primary model for chat & rewrite)
    # - GROQ_ESCALATION_MODEL: openai/gpt-oss-120b (Complex multi-hop reasoning)
    # Docs: https://console.groq.com/docs/openai
    # ══════════════════════════════════════════════════════════════
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "qwen/qwen3.8-27b"
    GROQ_ESCALATION_MODEL: str = "openai/gpt-oss-120b"
    GROQ_TIMEOUT: int = 60

    # ── Embeddings ───────────────────────────────────────
    EMBEDDING_MODEL: str = "nomic-embed-text"   # used by Ollama (college GPU server)
    ST_MODEL: str = "all-mpnet-base-v2"         # sentence-transformers model (768d, matches DB)
    EMBEDDING_DIMENSION: int = 768              # must match Vector() in database.py

    # ── FAISS (legacy, kept for migration) ───────────────
    FAISS_INDEX_PATH: str = str(Path(__file__).parent.parent.parent / "data" / "faiss_index")

    # ── Documents ────────────────────────────────────────
    UPLOAD_DIR: str = str(Path(__file__).parent.parent.parent / "data" / "documents")
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: List[str] = [".pdf", ".docx", ".txt", ".md", ".html", ".png", ".jpg", ".jpeg"]

    # ── RAG Settings ─────────────────────────────────────
    CHUNK_SIZE: int = 1024
    CHUNK_OVERLAP: int = 128
    TOP_K_RESULTS: int = 8
    RETRIEVAL_TOP_K: int = 20       # Retrieve more, then rerank
    RERANK_TOP_K: int = 8           # Final top-K after reranking
    SIMILARITY_THRESHOLD: float = 0.35
    CONFIDENCE_THRESHOLD: float = 0.5  # Below this → add disclaimer
    RERANKER_ENABLED: bool = True
    ENABLE_CROSS_ENCODER_ON_RENDER: bool = False

    # ── Knowledge Graph ──────────────────────────────────
    GRAPH_RETRIEVAL_ENABLED: bool = True       # fold graph signal into retrieval
    GRAPH_EXTRACTION_ENABLED: bool = True       # extract entities during ingestion
    GRAPH_EXTRACTION_MODEL: str = "qwen2.5:7b"  # offline/batch → use the stronger model
    GRAPH_MAX_HOPS: int = 2                      # neighbourhood expansion depth
    GRAPH_MAX_ENTITIES_PER_QUERY: int = 8        # seed entities matched per query
    GRAPH_MAX_CONTEXT_CHUNKS: int = 6            # synthesized relationship chunks fed to RRF
    GRAPH_ENTITY_FUZZY_THRESHOLD: float = 0.35   # pg_trgm similarity floor for name matching
    # RRF fusion weights — must be tuned together; graph is additive, not replacing.
    VECTOR_WEIGHT: float = 0.4
    BM25_WEIGHT: float = 0.3
    GRAPH_WEIGHT: float = 0.3

    # ── Security ─────────────────────────────────────────
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "change_this_password"
    SECRET_KEY: str = "change-this-to-a-secure-random-string"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    CORS_ORIGINS: str = ""  # Comma-separated list of allowed frontend URLs (e.g. https://my-app.vercel.app)
    CORS_ORIGIN_REGEX: str = r"https://.*\.vercel\.app"  # Allow Vercel production & preview URLs by default

    # ── Google OAuth ─────────────────────────────────────
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8100/api/admin/auth/google/callback"
    GOOGLE_FRONTEND_REDIRECT: str = "http://localhost:3000/admin"
    GOOGLE_ALLOWED_EMAILS: str = ""  # Comma-separated list; empty allows any authenticated Google user


    # ── MITS NbN Portal OAuth & API ───────────────────────
    NBN_BASE_URL: str = "https://nbn.mitsgwalior.in"
    NBN_CLIENT_ID: str = "mits-chatbot-v1"
    NBN_CLIENT_SECRET: str = ""
    NBN_REDIRECT_URI: str = "http://localhost:8100/api/auth/nbn/callback"
    NBN_FRONTEND_REDIRECT: str = "http://localhost:3000"
    NBN_ENCRYPTION_KEY: str = ""  # 32-byte Fernet key or derived from SECRET_KEY
    NBN_SCOPES: str = "profile:read no-dues:read noc:read bonafide:read"
    NBN_REQUEST_TIMEOUT: int = 15

    # ── Rate Limiting ────────────────────────────────────
    RATE_LIMIT_REQUESTS: int = 30
    RATE_LIMIT_WINDOW: int = 60  # seconds

    # ── Celery ───────────────────────────────────────────
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # ── Website Scraper ──────────────────────────────────
    SCRAPER_BASE_URL: str = "https://web.mitsgwalior.in/"
    SCRAPER_MAX_PAGES: int = 500
    SCRAPER_DELAY: float = 1.0        # seconds between requests (polite crawling)
    SCRAPER_TIMEOUT: int = 30         # per-page timeout in seconds
    SCRAPER_VERIFY_SSL: bool = True   # set False only for dev with broken certs
    # Comma-separated list of trusted MITS domains the crawler is allowed to follow.
    # Subdomains of these domains are also allowed.
    SCRAPER_ALLOWED_DOMAINS: str = "mitsgwalior.in,www.mitsgwalior.in,web.mitsgwalior.in"

    # ── Langfuse Observability ───────────────────────────
    LANGFUSE_ENABLED: bool = False
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_HOST: str = "http://localhost:3001"

    # ── Conversational Memory & LangGraph Checkpointer ───
    MEMORY_SHORT_TERM_LIMIT: int = 12
    MEMORY_RECENT_TOKEN_BUDGET: int = 2400
    MEMORY_SUMMARY_TOKEN_THRESHOLD: int = 1800
    MEMORY_SUMMARY_KEEP_RECENT: int = 6
    MEMORY_LONG_TERM_TOP_K: int = 5
    MEMORY_LONG_TERM_MIN_SIMILARITY: float = 0.68
    MEMORY_LONG_TERM_TTL_DAYS: int = 90
    LLM_CONTEXT_TOKEN_BUDGET: int = 6000
    GUEST_IDENTITY_TTL_SECONDS: int = 2592000  # 30 days
    CHECKPOINTER_POOL_MIN_SIZE: int = 2
    CHECKPOINTER_POOL_MAX_SIZE: int = 12

    # ── Render Keep-Alive ────────────────────────────────
    KEEP_ALIVE_ENABLED: bool = True
    KEEP_ALIVE_INTERVAL_SECONDS: int = 600  # 10 minutes
    KEEP_ALIVE_URL: str = ""  # Defaults to RENDER_EXTERNAL_URL/api/health/ping on Render

    @property
    def keep_alive_target_url(self) -> str:
        """Resolve public keep-alive ping URL when explicitly configured or on Render."""
        explicit = (self.KEEP_ALIVE_URL or "").strip().rstrip("/")
        if explicit:
            if explicit.endswith("/health") or explicit.endswith("/ping"):
                return explicit
            return f"{explicit}/api/health/ping"
        render_external = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
        if render_external:
            return f"{render_external}/api/health/ping"
        return ""

    @property
    def cross_encoder_active(self) -> bool:
        """Disable heavy PyTorch CrossEncoder on low-RAM Render containers unless explicitly enabled."""
        if not self.RERANKER_ENABLED:
            return False
        if os.getenv("RENDER", "").lower() == "true" and not self.ENABLE_CROSS_ENCODER_ON_RENDER:
            return False
        return True

    @property
    def postgres_psycopg_dsn(self) -> str:
        """Return standard postgresql:// DSN compatible with psycopg / AsyncPostgresSaver."""
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        url = self.DATABASE_URL
        if url.startswith("postgresql+asyncpg://"):
            url = url.replace("postgresql+asyncpg://", "postgresql://", 1)
        elif url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql://", 1)

        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            query = dict(parse_qsl(parts.query, keep_blank_values=True))
            query.pop("channel_binding", None)
            query.setdefault("connect_timeout", "15")
            if "sslmode" not in query and any(
                host.endswith(suffix)
                for suffix in (".render.com", ".neon.tech", ".supabase.co", ".supabase.com")
            ):
                query["sslmode"] = "require"
            return urlunsplit(
                (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
            )
        except Exception:
            return url

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    """Cached settings instance — avoids re-reading .env on every call."""
    return Settings()
