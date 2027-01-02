"""
Admin API for managing the chatbot.
Handles authentication, FAQ management, Analytics, and triggering the Crawler.
"""

import logging
import secrets
import time
from datetime import timedelta
from urllib.parse import urlencode, quote_plus
import httpx
from typing import List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, UploadFile, File
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, text, delete, or_

from app.models.schemas import (
    TokenResponse, FAQCreate, FAQUpdate, FAQResponse, AnalyticsOverview,
    GoogleVerifyRequest, GoogleAuthResponse
)
from app.models.database import get_db, FAQEntry, ChatHistory, Document, DocumentChunk, RLEvent, CrawlLog
from app.core.security import create_access_token, verify_token, authenticate_admin
from app.config import get_settings
from app.services.fallback_store import (
    get_fallback_analytics,
    get_seed_document_chunks,
    get_seed_documents,
    get_seed_faqs,
    is_db_connection_error,
    search_seed_documents_grouped,
)

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(prefix="/api/admin", tags=["Admin"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/admin/login")


# ── Auth Dependency ──────────────────────────────────────

async def get_current_admin(token: str = Depends(oauth2_scheme)):
    """Validate JWT token."""
    from app.core.security import verify_token
    payload = verify_token(token)
    if not payload or payload.get("sub") != settings.ADMIN_USERNAME:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload["sub"]


# ── Auth Endpoints ───────────────────────────────────────

@router.post("/login", response_model=TokenResponse)
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    if not authenticate_admin(form_data.username, form_data.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(data={"sub": settings.ADMIN_USERNAME})
    return {"access_token": access_token, "token_type": "bearer"}


# ── Google OAuth Endpoints ───────────────────────────────

@router.get("/auth/google/config")
async def get_google_oauth_config():
    """Returns Google Client ID and direct OAuth entrypoint."""
    return {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "login_url": "/api/admin/auth/google/login",
    }


_GOOGLE_OAUTH_STATE_PURPOSE = "admin_google_oauth_state"
_GOOGLE_OAUTH_STATE_TTL_SECONDS = 600
# Best-effort single-use nonce replay guard for callback URLs
_CONSUMED_GOOGLE_OAUTH_NONCES: dict[str, float] = {}


def _create_google_oauth_state() -> str:
    """Create a short-lived signed CSRF state token for Admin Google OAuth."""
    return create_access_token(
        {
            "sub": _GOOGLE_OAUTH_STATE_PURPOSE,
            "purpose": _GOOGLE_OAUTH_STATE_PURPOSE,
            "nonce": secrets.token_urlsafe(24),
        },
        expires_delta=timedelta(seconds=_GOOGLE_OAUTH_STATE_TTL_SECONDS),
    )


def _validate_google_oauth_state(state: Optional[str]) -> bool:
    """Verify signed CSRF state token and prevent single-worker nonce replay."""
    if not state or not state.strip():
        return False
    try:
        payload = verify_token(state.strip())
    except HTTPException:
        return False
    if payload.get("purpose") != _GOOGLE_OAUTH_STATE_PURPOSE:
        return False
    nonce = str(payload.get("nonce") or "").strip()
    if not nonce:
        return False
    now = time.time()
    expired = [k for k, exp_ts in _CONSUMED_GOOGLE_OAUTH_NONCES.items() if exp_ts <= now]
    for k in expired:
        _CONSUMED_GOOGLE_OAUTH_NONCES.pop(k, None)
    if nonce in _CONSUMED_GOOGLE_OAUTH_NONCES:
        return False
    _CONSUMED_GOOGLE_OAUTH_NONCES[nonce] = now + _GOOGLE_OAUTH_STATE_TTL_SECONDS
    return True


def _validate_admin_google_identity(info: dict) -> tuple[Optional[str], Optional[str]]:
    """
    Validate verified Google email and fail-closed GOOGLE_ALLOWED_EMAILS whitelist.
    Returns (normalized_email, error_code) where error_code is None on success.
    """
    email = str(info.get("email") or "").strip().lower()
    email_verified = info.get("email_verified") in (True, "true", "True", 1, "1")
    if not email or not email_verified:
        return None, "unverified_email"

    allowed = [e.strip().lower() for e in settings.GOOGLE_ALLOWED_EMAILS.split(",") if e.strip()]
    if not allowed or email not in allowed:
        return email, "unauthorized_email"
    return email, None


@router.post("/auth/google/verify", response_model=GoogleAuthResponse)
async def verify_google_credential(body: GoogleVerifyRequest):
    """
    Verify Google Identity Services (GIS) ID token credential from frontend.
    Validates token via Google's tokeninfo endpoint, checks audience & verified email,
    and returns a system access_token.
    """
    credential = body.credential.strip()
    if not credential:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing Google credential",
        )

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": credential},
            )
            if resp.status_code != 200:
                logger.error(f"Google tokeninfo error: {resp.text}")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid Google credential token",
                )
            info = resp.json()

        # Validate Audience (Client ID)
        aud = info.get("aud")
        if aud != settings.GOOGLE_CLIENT_ID:
            logger.warning(f"Google OAuth client_id mismatch: aud={aud} vs {settings.GOOGLE_CLIENT_ID}")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google Client ID mismatch",
            )

        email, identity_err = _validate_admin_google_identity(info)
        if identity_err == "unverified_email":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google email is not verified",
            )
        if identity_err == "unauthorized_email":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Email '{email}' is not authorized for admin access",
            )

        # Create system JWT token with sub=ADMIN_USERNAME for full admin access
        user_info = {
            "email": email,
            "name": info.get("name", email.split("@")[0]),
            "picture": info.get("picture", ""),
        }
        access_token = create_access_token(
            data={
                "sub": settings.ADMIN_USERNAME,
                "email": email,
                "name": user_info["name"],
                "picture": user_info["picture"],
                "auth_provider": "google",
            }
        )

        return {
            "access_token": access_token,
            "token_type": "bearer",
            "user": user_info,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Google auth verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to authenticate with Google: {str(e)}",
        )


@router.get("/auth/google/login")
async def google_oauth_login():
    """Redirects the browser to Google's OAuth 2.0 authorization screen with signed CSRF state."""
    state = _create_google_oauth_state()
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "offline",
        "prompt": "select_account",
    }
    google_url = f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"
    return RedirectResponse(url=google_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/auth/google/callback")
async def google_oauth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
):
    """
    Google OAuth 2.0 callback endpoint.
    Validates CSRF state, exchanges code for tokens, verifies email_verified & whitelist,
    issues a JWT token, and redirects back to the frontend admin dashboard.
    """
    if error:
        logger.error(f"Google OAuth callback error: {error}")
        return RedirectResponse(
            url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?error={quote_plus(error)}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    if not code:
        return RedirectResponse(
            url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?error=missing_code",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    if not _validate_google_oauth_state(state):
        logger.warning("Google OAuth callback rejected invalid or replayed state")
        return RedirectResponse(
            url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?error=invalid_state",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if token_resp.status_code != 200:
                logger.error(f"Google token exchange failed: {token_resp.text}")
                return RedirectResponse(
                    url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?error=token_exchange_failed",
                    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
                )
            token_data = token_resp.json()
            google_access_token = token_data.get("access_token")

            # Fetch user profile
            user_resp = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {google_access_token}"},
            )
            if user_resp.status_code != 200:
                logger.error(f"Failed to fetch Google userinfo: {user_resp.text}")
                return RedirectResponse(
                    url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?error=userinfo_failed",
                    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
                )
            user_info = user_resp.json()

        email, identity_err = _validate_admin_google_identity(user_info)
        if identity_err:
            return RedirectResponse(
                url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?error={identity_err}",
                status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            )

        access_token = create_access_token(
            data={
                "sub": settings.ADMIN_USERNAME,
                "email": email,
                "name": user_info.get("name", "Admin"),
                "picture": user_info.get("picture", ""),
                "auth_provider": "google",
            }
        )

        return RedirectResponse(
            url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?token={access_token}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )
    except Exception as e:
        logger.error(f"Google OAuth callback exception: {e}")
        return RedirectResponse(
            url=f"{settings.GOOGLE_FRONTEND_REDIRECT}?error=server_error",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )



# ── Analytics ────────────────────────────────────────────

async def _collect_admin_system_health(db: Optional[AsyncSession], db_error: Optional[Exception] = None) -> dict:
    """Collect DB, Redis, and LLM status cleanly for the Admin Overview panel."""
    system_health = {"database": "unknown", "redis": "unknown", "ollama": "unknown"}

    if db_error is not None or db is None:
        msg = str(db_error or "unreachable")[:80]
        system_health["database"] = f"error: {msg} (fallback active)"
    else:
        try:
            await db.execute(text("SELECT 1"))
            system_health["database"] = "ok"
        except Exception as e:
            system_health["database"] = f"error: {str(e)[:80]}"
            logger.warning(f"Admin health-check: DB error: {e}")

    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
        await r.ping()
        await r.aclose()
        system_health["redis"] = "ok"
    except Exception as e:
        system_health["redis"] = "unreachable"
        logger.warning(f"Admin health-check: Redis error: {e}")

    try:
        from app.services.llm_service import check_ollama_health
        groq_ok = await check_ollama_health()
        system_health["ollama"] = "ok (groq)" if groq_ok else "groq unreachable"
    except Exception as e:
        system_health["ollama"] = f"groq error: {e}"
        logger.warning(f"Admin health-check: Groq error: {e}")

    return system_health


@router.get("/analytics", response_model=AnalyticsOverview)
async def get_analytics(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Fetch high-level usage analytics."""
    try:
        total_chats_res = await db.execute(select(func.count(ChatHistory.id)))
        total_chats = total_chats_res.scalar() or 0

        total_docs_res = await db.execute(select(func.count(Document.id)))
        total_docs = total_docs_res.scalar() or 0

        avg_time_res = await db.execute(select(func.avg(ChatHistory.response_time_ms)))
        avg_response_time_ms = float(avg_time_res.scalar() or 0.0)

        top_intents_res = await db.execute(
            select(ChatHistory.intent, func.count(ChatHistory.id).label("count"))
            .group_by(ChatHistory.intent)
            .order_by(desc("count"))
            .limit(5)
        )
        top_categories = [{"name": row[0] or "general", "count": row[1]} for row in top_intents_res.all()]

        helpful_res = await db.execute(select(func.count(ChatHistory.id)).where(ChatHistory.was_helpful == True))
        helpful_count = helpful_res.scalar() or 0

        rated_res = await db.execute(select(func.count(ChatHistory.id)).where(ChatHistory.was_helpful.isnot(None)))
        rated_count = rated_res.scalar() or 0

        helpful_percentage = (helpful_count / rated_count * 100) if rated_count > 0 else 0.0

        avg_conf_res = await db.execute(select(func.avg(ChatHistory.confidence)))
        avg_confidence = float(avg_conf_res.scalar() or 0.0)

        low_conf_res = await db.execute(select(func.count(ChatHistory.id)).where(ChatHistory.confidence < 0.3))
        low_conf_count = low_conf_res.scalar() or 0
        hallucination_rate = (low_conf_count / total_chats * 100) if total_chats > 0 else 0.0

        recent_res = await db.execute(
            select(ChatHistory)
            .order_by(desc(ChatHistory.created_at))
            .limit(10)
        )
        recent_chats = [
            {
                "id": c.id,
                "question": c.question,
                "answer": c.answer[:200] + "..." if len(c.answer) > 200 else c.answer,
                "intent": c.intent or "general",
                "confidence": float(c.confidence or 0.0),
                "response_time_ms": int(c.response_time_ms or 0),
                "was_helpful": c.was_helpful,
                "created_at": c.created_at
            } for c in recent_res.scalars().all()
        ]

        system_health = await _collect_admin_system_health(db)

        daily_counts_res = await db.execute(
            text("""
                SELECT DATE(created_at) as day, COUNT(*) as count
                FROM chat_history
                WHERE created_at >= NOW() - INTERVAL '7 days'
                GROUP BY DATE(created_at)
                ORDER BY day ASC
            """)
        )
        daily_chat_counts = [
            {"date": str(row[0]), "count": row[1]}
            for row in daily_counts_res.fetchall()
        ]

        return AnalyticsOverview(
            total_chats=total_chats,
            total_documents=total_docs,
            avg_response_time_ms=avg_response_time_ms,
            top_categories=top_categories,
            daily_chat_counts=daily_chat_counts,
            helpful_percentage=helpful_percentage,
            avg_confidence=avg_confidence,
            hallucination_rate=hallucination_rate,
            recent_chats=recent_chats,
            system_health=system_health
        )
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        logger.warning(f"PostgreSQL unavailable on GET /api/admin/analytics ({e}); serving fallback stats")
        fb = get_fallback_analytics()
        system_health = await _collect_admin_system_health(None, db_error=e)
        return AnalyticsOverview(
            total_chats=fb["total_chats"],
            total_documents=fb["total_documents"],
            avg_response_time_ms=fb["avg_response_time_ms"],
            top_categories=fb["top_categories"],
            daily_chat_counts=fb["daily_chat_counts"],
            helpful_percentage=fb["helpful_percentage"],
            avg_confidence=fb["avg_confidence"],
            hallucination_rate=fb["hallucination_rate"],
            recent_chats=fb["recent_chats"],
            system_health=system_health,
        )


# ── Chat History Management ────────────────────────────────

@router.get("/chats")
async def get_all_chats(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Fetch complete chat history (paginated)."""
    try:
        result = await db.execute(
            select(ChatHistory)
            .order_by(desc(ChatHistory.created_at))
            .offset(offset)
            .limit(limit)
        )
        chats = result.scalars().all()

        total_res = await db.execute(select(func.count(ChatHistory.id)))
        total_count = total_res.scalar() or 0

        return {
            "total": total_count,
            "chats": [
                {
                    "id": c.id,
                    "question": c.question,
                    "answer": c.answer,
                    "intent": c.intent,
                    "confidence": c.confidence,
                    "response_time_ms": c.response_time_ms,
                    "was_helpful": c.was_helpful,
                    "created_at": c.created_at,
                    "session_id": c.session_id,
                    "citations": c.citations or [],
                    "chunks_count": len(c.citations or []),
                } for c in chats
            ]
        }
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        fb = get_fallback_analytics()
        all_pairs = fb["all_pairs"]
        sliced = all_pairs[offset : offset + limit]
        return {
            "total": len(all_pairs),
            "chats": [
                {
                    "id": p["id"],
                    "question": p["question"],
                    "answer": p["full_answer"],
                    "intent": p["intent"],
                    "confidence": p["confidence"],
                    "response_time_ms": p["response_time_ms"],
                    "was_helpful": p["was_helpful"],
                    "created_at": p["created_at"],
                    "session_id": p["session_id"],
                    "citations": p["citations"],
                    "chunks_count": len(p["citations"]),
                }
                for p in sliced
            ],
        }


@router.get("/chats/{chat_id}/chunks")
async def get_chat_chunks(
    chat_id: str,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """
    Get the top source chunks (up to 8) used by the chatbot for this query.
    If full chunk texts are already stored in citations JSON, returns them directly.
    Otherwise reconstructs the chunks using hybrid retrieval + reranker and persists them.
    """
    result = await db.execute(select(ChatHistory).where(ChatHistory.id == chat_id))
    chat = result.scalar_one_or_none()
    if not chat:
        raise HTTPException(status_code=404, detail="Chat interaction not found")
        
    citations = chat.citations or []
    has_text = any(bool(c.get("chunk_text") or c.get("text")) for c in citations if isinstance(c, dict))
    if has_text:
        return {
            "chat_id": chat.id,
            "question": chat.question,
            "chunks_count": len(citations),
            "chunks": citations
        }
        
    # Reconstruct chunks for this question
    try:
        from app.services.embeddings import generate_embedding
        from app.services.pgvector_store import get_pgvector_store
        from app.services.reranker import rerank
        settings = get_settings()
        store = get_pgvector_store()
        
        emb = await generate_embedding(chat.question)
        category_filter = chat.intent if chat.intent not in ("general", "greeting", "out_of_scope", None) else None
        results = await store.hybrid_search(
            db=db,
            query=chat.question,
            query_embedding=emb,
            top_k=settings.RETRIEVAL_TOP_K,
            category=category_filter
        )
        if results:
            reranked = rerank(
                question=chat.question,
                candidates=results,
                top_k=settings.RERANK_TOP_K
            )
            reconstructed_chunks = [
                {
                    "id": ch.get("id", ""),
                    "chunk_id": ch.get("id", ""),
                    "chunk_index": ch.get("chunk_index", 0),
                    "title": ch.get("filename", "Unknown Document"),
                    "filename": ch.get("filename", "Unknown Document"),
                    "chunk_text": ch.get("text", ""),
                    "category": ch.get("category", ""),
                    "relevance_score": round(ch.get("rerank_score", ch.get("score", 0)), 3),
                    "source_type": ch.get("source_type", "uploaded"),
                    "trust_score": float(ch.get("trust_score", 0.5)),
                }
                for ch in reranked
            ]
            chat.citations = reconstructed_chunks
            await db.commit()
            return {
                "chat_id": chat.id,
                "question": chat.question,
                "chunks_count": len(reconstructed_chunks),
                "chunks": reconstructed_chunks
            }
    except Exception as e:
        logger.warning(f"Failed to reconstruct chunks for chat {chat_id}: {e}")
        
    return {
        "chat_id": chat.id,
        "question": chat.question,
        "chunks_count": len(citations),
        "chunks": citations
    }


@router.get("/failed-queries")
async def get_failed_queries(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Fetch queries that had low confidence (< 0.4) or were marked unhelpful."""
    try:
        result = await db.execute(
            select(ChatHistory)
            .where((ChatHistory.confidence < 0.4) | (ChatHistory.was_helpful == False))
            .order_by(desc(ChatHistory.created_at))
            .limit(100)
        )
        chats = result.scalars().all()
        return [
            {
                "id": c.id,
                "question": c.question,
                "answer": c.answer,
                "intent": c.intent,
                "confidence": c.confidence,
                "was_helpful": c.was_helpful,
                "created_at": c.created_at,
                "session_id": c.session_id
            } for c in chats
        ]
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return []


@router.get("/rl-audit")
async def get_rl_audit(
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Return continuous RL reward/penalty audit ledger and top affected chunks."""
    try:
        events_res = await db.execute(
            select(RLEvent).order_by(desc(RLEvent.created_at)).limit(limit)
        )
        events = events_res.scalars().all()

        total = len(events)
        positive = sum(1 for e in events if e.reward > 0)
        negative = sum(1 for e in events if e.reward < 0)
        evictions = sum(1 for e in events if e.cache_evicted)
        avg_reward = round(sum(e.reward for e in events) / total, 3) if total else 0.0

        pos_chunks_res = await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.rl_reward > 1.0)
            .order_by(desc(DocumentChunk.rl_reward))
            .limit(5)
        )
        neg_chunks_res = await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.rl_reward < 1.0)
            .order_by(DocumentChunk.rl_reward)
            .limit(5)
        )

        return {
            "summary": {
                "total_events": total,
                "positive_events": positive,
                "negative_events": negative,
                "cache_evictions": evictions,
                "avg_reward": avg_reward,
            },
            "events": [
                {
                    "id": e.id,
                    "chat_id": e.chat_id,
                    "session_id": e.session_id,
                    "user_identifier": e.user_identifier,
                    "intent": e.intent or "general",
                    "rating": e.rating,
                    "reward": e.reward,
                    "reward_delta": e.reward_delta,
                    "chunks_affected": e.chunks_affected,
                    "cache_evicted": e.cache_evicted,
                    "feedback_text": e.feedback_text,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
                for e in events
            ],
            "top_rewarded_chunks": [
                {
                    "id": c.id,
                    "filename": c.filename or "Unknown",
                    "rl_reward": c.rl_reward,
                    "positive_count": c.rl_positive_count,
                    "negative_count": c.rl_negative_count,
                    "preview": c.chunk_text[:120],
                }
                for c in pos_chunks_res.scalars().all()
            ],
            "top_penalized_chunks": [
                {
                    "id": c.id,
                    "filename": c.filename or "Unknown",
                    "rl_reward": c.rl_reward,
                    "positive_count": c.rl_positive_count,
                    "negative_count": c.rl_negative_count,
                    "preview": c.chunk_text[:120],
                }
                for c in neg_chunks_res.scalars().all()
            ],
        }
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return {
            "summary": {
                "total_events": 0,
                "positive_events": 0,
                "negative_events": 0,
                "cache_evictions": 0,
                "avg_reward": 0.0,
            },
            "events": [],
            "top_rewarded_chunks": [],
            "top_penalized_chunks": [],
        }


# ── Document Management ────────────────────────────────────

@router.get("/crawl-logs")
async def get_crawl_logs(
    limit: int = 10,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """Return recent web crawl runs (nightly 12 AM & manual)."""
    try:
        res = await db.execute(select(CrawlLog).order_by(desc(CrawlLog.created_at)).limit(limit))
        return [
            {
                "id": r.id,
                "trigger": r.trigger,
                "pages_processed": r.pages_processed,
                "chunks_indexed": r.chunks_indexed,
                "errors": r.errors,
                "elapsed_seconds": r.elapsed_seconds,
                "summary": r.summary,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in res.scalars().all()
        ]
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return []


@router.get("/documents")
async def list_documents(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """List all ingested documents."""
    try:
        result = await db.execute(select(Document).order_by(desc(Document.uploaded_at)))
        docs = result.scalars().all()
        return [
            {
                "id": d.id,
                "filename": d.filename,
                "category": d.category,
                "chunk_count": d.chunk_count,
                "created_at": d.uploaded_at
            } for d in docs
        ]
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return get_seed_documents()


@router.get("/documents/search")
async def search_documents_and_chunks(
    q: str,
    limit: int = 100,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """
    Search across document filenames, categories, and chunk text contents simultaneously.
    Returns grouped results: documents with their matching chunk details.
    """
    cleaned_q = q.strip()
    if not cleaned_q:
        return {"query": "", "total_documents": 0, "total_chunks": 0, "documents": []}

    search_pattern = f"%{cleaned_q}%"

    try:
        chunk_stmt = (
            select(
                DocumentChunk.id.label("chunk_id"),
                DocumentChunk.chunk_index,
                DocumentChunk.chunk_text,
                Document.id.label("doc_id"),
                Document.filename,
                Document.category,
                Document.chunk_count,
                Document.uploaded_at,
            )
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(DocumentChunk.chunk_text.ilike(search_pattern))
            .order_by(Document.filename, DocumentChunk.chunk_index)
            .limit(limit)
        )
        chunk_res = await db.execute(chunk_stmt)
        chunk_rows = chunk_res.fetchall()

        doc_stmt = (
            select(Document)
            .where(
                or_(
                    Document.filename.ilike(search_pattern),
                    Document.category.ilike(search_pattern),
                )
            )
            .order_by(Document.filename)
            .limit(50)
        )
        doc_res = await db.execute(doc_stmt)
        doc_rows = doc_res.scalars().all()
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return search_seed_documents_grouped(cleaned_q, limit=limit)

    grouped = {}
    for r in chunk_rows:
        d_id = str(r.doc_id)
        if d_id not in grouped:
            grouped[d_id] = {
                "id": d_id,
                "filename": r.filename,
                "category": r.category,
                "chunk_count": r.chunk_count,
                "created_at": r.uploaded_at.isoformat() if r.uploaded_at else "",
                "matched_chunks": [],
            }
        grouped[d_id]["matched_chunks"].append({
            "id": str(r.chunk_id),
            "chunk_index": r.chunk_index,
            "content": r.chunk_text,
            "token_count": len(r.chunk_text.split()),
        })

    for d in doc_rows:
        d_id = str(d.id)
        if d_id not in grouped:
            grouped[d_id] = {
                "id": d_id,
                "filename": d.filename,
                "category": d.category,
                "chunk_count": d.chunk_count,
                "created_at": d.uploaded_at.isoformat() if d.uploaded_at else "",
                "matched_chunks": [],
            }

    docs_list = list(grouped.values())
    total_matched_chunks = sum(len(d["matched_chunks"]) for d in docs_list)

    return {
        "query": cleaned_q,
        "total_documents": len(docs_list),
        "total_chunks": total_matched_chunks,
        "documents": docs_list,
    }



@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Delete a document and all its associated vector chunks."""
    # Delete chunks first
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id))
    
    # Delete the document
    await db.execute(delete(Document).where(Document.id == doc_id))
    
    await db.commit()
    return {"message": "Document and chunks successfully deleted"}


@router.get("/documents/{doc_id}/chunks")
async def list_document_chunks(
    doc_id: str,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Get all text chunks for a specific document."""
    if doc_id.startswith("seed-doc-"):
        return get_seed_document_chunks(doc_id)
    try:
        result = await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == doc_id)
            .order_by(DocumentChunk.chunk_index)
        )
        chunks = result.scalars().all()
        return [
            {
                "id": c.id,
                "chunk_index": c.chunk_index,
                "content": c.chunk_text,
                "token_count": len(c.chunk_text.split())
            } for c in chunks
        ]
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return get_seed_document_chunks(doc_id)


class ChunkUpdateRequest(BaseModel):
    content: str


@router.patch("/chunks/{chunk_id}")
async def update_chunk(
    chunk_id: str,
    body: ChunkUpdateRequest,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """
    Edit a document chunk's text and automatically re-run the embedding pipeline.

    Steps performed on save (no code changes needed):
      1. Update chunk_text in the database.
      2. Re-embed the new text via Ollama (nomic-embed-text, 768-dim).
      3. Store the fresh vector in pgvector (overwrites old embedding).
      4. Invalidate the semantic response cache so stale answers aren't served.

    Returns the updated chunk details including new token count.
    """
    new_text = body.content.strip()
    if not new_text:
        raise HTTPException(status_code=400, detail="Chunk content cannot be empty.")

    # 1. Fetch the existing chunk
    chunk = await db.get(DocumentChunk, chunk_id)
    if not chunk:
        raise HTTPException(status_code=404, detail="Chunk not found.")

    old_text = chunk.chunk_text

    # 2. Update text in DB
    chunk.chunk_text = new_text
    await db.flush()

    # 3. Re-embed with Ollama pipeline (synchronous inside async context)
    try:
        from app.services.embeddings import generate_embedding
        new_embedding = await generate_embedding(new_text)
        chunk.embedding = new_embedding
        logger.info(
            f"Chunk {chunk_id} re-embedded | "
            f"old_tokens={len(old_text.split())} new_tokens={len(new_text.split())}"
        )
    except Exception as e:
        # If embedding fails, still save the text but log the error
        logger.error(f"Re-embedding chunk {chunk_id} failed: {e}. Text saved without vector update.")
        await db.commit()
        return {
            "id": chunk.id,
            "chunk_index": chunk.chunk_index,
            "content": chunk.chunk_text,
            "token_count": len(new_text.split()),
            "embedding_updated": False,
            "warning": "Text saved but vector re-embedding failed. Search may be temporarily stale.",
        }

    # 4. Commit to DB (text + vector updated atomically)
    await db.commit()

    # 5. Invalidate semantic cache so stale responses are cleared immediately
    try:
        from app.services.cache_service import invalidate_cache
        await invalidate_cache()
        logger.info(f"Semantic cache invalidated after chunk {chunk_id} edit.")
    except Exception as e:
        logger.warning(f"Cache invalidation failed after chunk edit: {e}")

    return {
        "id": chunk.id,
        "chunk_index": chunk.chunk_index,
        "content": chunk.chunk_text,
        "token_count": len(new_text.split()),
        "embedding_updated": True,
        "message": "Chunk text updated and vector re-embedded successfully. Pipeline is live.",
    }


# ── FAQ Management ───────────────────────────────────────



@router.get("/faqs", response_model=list[FAQResponse])
async def list_faqs(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """List all FAQs."""
    try:
        result = await db.execute(select(FAQEntry).order_by(desc(FAQEntry.priority)))
        return result.scalars().all()
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        return get_seed_faqs()


@router.post("/faqs", response_model=FAQResponse)
async def create_faq(
    faq: FAQCreate,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Create a new FAQ entry."""
    new_faq = FAQEntry(**faq.model_dump())
    db.add(new_faq)
    await db.commit()
    await db.refresh(new_faq)
    # Invalidate cache so the new FAQ is served immediately
    from app.services.cache_service import invalidate_cache
    await invalidate_cache()
    return new_faq


@router.post("/faqs/bulk-csv")
async def import_faqs_csv(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Import FAQs in bulk from a CSV file."""
    import csv as _csv
    import io

    if not file.filename.lower().endswith('.csv'):
        raise HTTPException(400, "Only CSV files are accepted")

    content = await file.read()
    text = content.decode("utf-8", errors="ignore")

    reader = _csv.DictReader(io.StringIO(text))
    inserted = 0
    errors = []

    for i, row in enumerate(reader, start=2):  # start=2 because row 1 is header
        q = (row.get("question") or "").strip().strip('"')
        a = (row.get("answer") or "").strip().strip('"')
        cat = (row.get("category") or "").strip()

        if not q or not a:
            errors.append(f"Row {i}: missing question or answer")
            continue

        try:
            prio = int(row.get("priority") or 0)
        except ValueError:
            prio = 0

        new_faq = FAQEntry(question=q, answer=a, category=cat or None, priority=prio)
        db.add(new_faq)
        inserted += 1

    if inserted > 0:
        await db.commit()
        # Invalidate response cache so new FAQs are served immediately
        from app.services.cache_service import invalidate_cache
        await invalidate_cache()

    return {
        "inserted": inserted,
        "errors": errors,
        "message": f"Successfully imported {inserted} FAQs" + (f" ({len(errors)} rows skipped)" if errors else ""),
    }


@router.put("/faqs/{faq_id}", response_model=FAQResponse)
async def update_faq(
    faq_id: str,
    faq_update: FAQUpdate,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Update an FAQ entry."""
    faq = await db.get(FAQEntry, faq_id)
    if not faq:
        raise HTTPException(status_code=404, detail="FAQ not found")

    update_data = faq_update.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(faq, key, value)

    await db.commit()
    await db.refresh(faq)

    # Invalidate cache so updated answers are served immediately
    from app.services.cache_service import invalidate_cache
    await invalidate_cache()

    return faq


@router.delete("/faqs/{faq_id}")
async def delete_faq(
    faq_id: str,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Delete an FAQ entry."""
    faq = await db.get(FAQEntry, faq_id)
    if not faq:
        raise HTTPException(status_code=404, detail="FAQ not found")
    await db.delete(faq)
    await db.commit()

    # Invalidate cache so removed FAQs are no longer served
    from app.services.cache_service import invalidate_cache
    await invalidate_cache()

    return {"status": "ok"}


# ── Crawler Management ───────────────────────────────────

class CrawlRequest(BaseModel):
    seed_urls: Optional[List[str]] = None
    max_pages: Optional[int] = None


_active_crawl_task = None


@router.get("/crawl/status")
async def get_crawl_status(admin: str = Depends(get_current_admin)):
    """Return live progress state for the currently running or most recent crawl."""
    from app.services.crawl_progress import crawl_tracker
    return crawl_tracker.snapshot()


@router.post("/crawl/stop")
async def stop_crawl(admin: str = Depends(get_current_admin)):
    """Request graceful stop of the active web crawl."""
    from app.services.crawl_progress import crawl_tracker
    stopped = crawl_tracker.request_cancel()
    return {
        "status": "cancelling" if stopped else "idle",
        "crawl": crawl_tracker.snapshot(),
    }


@router.post("/crawl")
async def trigger_crawl(
    body: Optional[CrawlRequest] = None,
    url: str = None,
    max_pages: int = None,
    admin: str = Depends(get_current_admin)
):
    """Trigger the smart crawler with live progress tracking.

    Optional JSON body: {"seed_urls": ["https://...", ...], "max_pages": 150}
    """
    import asyncio
    from app.services.crawl_progress import crawl_tracker

    global _active_crawl_task
    if crawl_tracker.is_running():
        return {
            "status": "already_running",
            "message": "A crawl is already in progress.",
            "crawl": crawl_tracker.snapshot(),
        }

    seed_urls = (body.seed_urls if body else None) or []
    target_url = (url or settings.SCRAPER_BASE_URL).strip()
    resolved_max_pages = max(1, min(1000, max_pages or (body.max_pages if body and body.max_pages else None) or settings.SCRAPER_MAX_PAGES))

    crawl_tracker.start(target_url=target_url, max_pages=resolved_max_pages)

    async def run_crawl_task():
        from app.models.database import async_session
        from app.services.ingestion_pipeline import crawl_and_ingest
        try:
            async with async_session() as db:
                logger.info(
                    f"Starting background crawl | url={target_url} | seed_urls={len(seed_urls)} | max_pages={resolved_max_pages}"
                )
                await crawl_and_ingest(
                    db,
                    base_url=target_url,
                    max_pages=resolved_max_pages,
                    seed_urls=seed_urls or None,
                    track_progress=True,
                )
        except Exception as exc:
            logger.error(f"Background crawl failed: {exc}", exc_info=True)
            if crawl_tracker.is_running():
                crawl_tracker.finish(status="failed", error_message=str(exc))

    _active_crawl_task = asyncio.create_task(run_crawl_task())
    return {
        "status": "accepted",
        "message": f"Crawler started | limit={resolved_max_pages} pages",
        "crawl": crawl_tracker.snapshot(),
    }


# ── Golden Knowledge ─────────────────────────────────────

@router.post("/upload-knowledge")
async def upload_knowledge_base(
    file: UploadFile = File(...),
    category: str = "general",
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin),
):
    """
    Upload a curated Markdown knowledge file (Golden Knowledge).

    The file is chunked, embedded, and stored in pgvector with:
    - trust_score = 1.0  (highest priority in hybrid retrieval)
    - source_type = 'golden_knowledge'

    Query params:
    - category: Knowledge category tag (e.g. 'admissions', 'placements', 'general')
    """
    if not file.filename.lower().endswith(('.md', '.txt', '.markdown')):
        raise HTTPException(400, "Only Markdown (.md) or Text (.txt) files are accepted")

    content = await file.read()
    markdown_text = content.decode("utf-8", errors="ignore")

    if not markdown_text.strip():
        raise HTTPException(400, "File is empty")

    from app.services.ingestion_pipeline import ingest_markdown_file
    from app.services.cache_service import invalidate_cache

    chunks_created = await ingest_markdown_file(
        db, markdown_text, file.filename,
        source="manual_upload",
        category=category,
    )

    # Invalidate cache so new knowledge is served immediately
    await invalidate_cache()

    return {
        "status": "success",
        "chunks_indexed": chunks_created,
        "category": category,
        "trust_score": 1.0,
        "message": f"Golden knowledge ingested: {chunks_created} chunks with maximum trust priority.",
    }


@router.post("/reseed-golden")
async def reseed_golden_knowledge(
    background_tasks: BackgroundTasks,
    admin: str = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Force re-seed golden knowledge base from CSV and Markdown files.
    Removes existing golden chunks and re-ingests from source files.
    Runs in background — returns immediately.
    """
    async def _reseed():
        from app.models.database import async_session
        from app.services.ingestion_pipeline import seed_golden_knowledge_from_files
        from sqlalchemy import text

        async with async_session() as db:
            # Remove existing golden chunks + their document rows, then re-seed
            # from source files via the shared, single-source seeding helper.
            await db.execute(text(
                "DELETE FROM document_chunks WHERE source_type = 'golden_knowledge'"
            ))
            await db.execute(text(
                "DELETE FROM documents WHERE source_url IN ('seed_faqs_csv', 'golden_knowledge_md', 'manual_upload')"
            ))
            await db.commit()
            logger.info("Cleared existing golden knowledge chunks")

            seeded = await seed_golden_knowledge_from_files(db, force=True)
            logger.info(f"Golden knowledge reseed complete: {seeded} total chunks")

    background_tasks.add_task(_reseed)
    return {"status": "accepted", "message": "Golden knowledge reseed started in background"}

