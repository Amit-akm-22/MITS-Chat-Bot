"""
Admin API for managing the chatbot.
Handles authentication, FAQ management, Analytics, and triggering the Crawler.
"""

import logging
import httpx
from typing import List, Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, UploadFile, File
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, text, delete

from app.models.schemas import (
    TokenResponse, FAQCreate, FAQUpdate, FAQResponse, AnalyticsOverview
)
from app.models.database import get_db, FAQEntry, ChatHistory, Document, DocumentChunk
from app.core.security import create_access_token, authenticate_admin
from app.config import get_settings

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


# ── Analytics ────────────────────────────────────────────

@router.get("/analytics", response_model=AnalyticsOverview)
async def get_analytics(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Fetch high-level usage analytics."""
    # Total chats
    total_chats_res = await db.execute(select(func.count(ChatHistory.id)))
    total_chats = total_chats_res.scalar() or 0

    # Total documents
    total_docs_res = await db.execute(select(func.count(Document.id)))
    total_docs = total_docs_res.scalar() or 0

    # Average response time
    avg_time_res = await db.execute(select(func.avg(ChatHistory.response_time_ms)))
    avg_response_time_ms = float(avg_time_res.scalar() or 0.0)

    # Top categories/intents
    top_intents_res = await db.execute(
        select(ChatHistory.intent, func.count(ChatHistory.id).label("count"))
        .group_by(ChatHistory.intent)
        .order_by(desc("count"))
        .limit(5)
    )
    top_categories = [{"name": row[0] or "general", "count": row[1]} for row in top_intents_res.all()]

    # Helpful percentage
    helpful_res = await db.execute(select(func.count(ChatHistory.id)).where(ChatHistory.was_helpful == True))
    helpful_count = helpful_res.scalar() or 0

    rated_res = await db.execute(select(func.count(ChatHistory.id)).where(ChatHistory.was_helpful.isnot(None)))
    rated_count = rated_res.scalar() or 0

    helpful_percentage = (helpful_count / rated_count * 100) if rated_count > 0 else 0.0

    # Average confidence
    avg_conf_res = await db.execute(select(func.avg(ChatHistory.confidence)))
    avg_confidence = float(avg_conf_res.scalar() or 0.0)

    # Hallucination Rate (confidence < 0.3)
    low_conf_res = await db.execute(select(func.count(ChatHistory.id)).where(ChatHistory.confidence < 0.3))
    low_conf_count = low_conf_res.scalar() or 0
    hallucination_rate = (low_conf_count / total_chats * 100) if total_chats > 0 else 0.0

    # Recent chats (last 10)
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
            "intent": c.intent,
            "confidence": c.confidence,
            "response_time_ms": c.response_time_ms,
            "was_helpful": c.was_helpful,
            "created_at": c.created_at
        } for c in recent_res.scalars().all()
    ]

    # ── Live System Health Checks ────────────────────────────
    system_health = {"database": "unknown", "redis": "unknown", "ollama": "unknown"}

    # 1. PostgreSQL check (reuse the existing DB session)
    try:
        await db.execute(text("SELECT 1"))
        system_health["database"] = "ok"
    except Exception as e:
        system_health["database"] = f"error: {str(e)[:80]}"
        logger.warning(f"Admin health-check: DB error: {e}")

    # 2. Redis check
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
        await r.ping()
        await r.aclose()
        system_health["redis"] = "ok"
    except Exception as e:
        system_health["redis"] = f"unreachable"
        logger.warning(f"Admin health-check: Redis error: {e}")

    # 3. Ollama check
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
            if resp.status_code == 200:
                models = [m["name"] for m in resp.json().get("models", [])]
                has_llm = any(settings.OLLAMA_MODEL in m for m in models)
                system_health["ollama"] = "ok" if has_llm else f"missing {settings.OLLAMA_MODEL}"
            else:
                system_health["ollama"] = "error"
    except Exception as e:
        system_health["ollama"] = "unreachable"
        logger.warning(f"Admin health-check: Ollama error: {e}")

    # Daily chat counts (last 7 days)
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


# ── Chat History Management ────────────────────────────────

@router.get("/chats")
async def get_all_chats(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Fetch complete chat history (paginated)."""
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
                "session_id": c.session_id
            } for c in chats
        ]
    }


@router.get("/failed-queries")
async def get_failed_queries(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """Fetch queries that had low confidence (< 0.4) or were marked unhelpful."""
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


# ── Document Management ────────────────────────────────────

@router.get("/documents")
async def list_documents(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """List all ingested documents."""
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


# ── FAQ Management ───────────────────────────────────────


@router.get("/faqs", response_model=list[FAQResponse])
async def list_faqs(
    db: AsyncSession = Depends(get_db),
    admin: str = Depends(get_current_admin)
):
    """List all FAQs."""
    result = await db.execute(select(FAQEntry).order_by(desc(FAQEntry.priority)))
    return result.scalars().all()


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


@router.post("/crawl")
async def trigger_crawl(
    background_tasks: BackgroundTasks,
    body: Optional[CrawlRequest] = None,
    url: str = None,
    max_pages: int = None,
    admin: str = Depends(get_current_admin)
):
    """Trigger the smart crawler.

    Optional JSON body: {"seed_urls": ["https://...", ...]} to pre-seed the
    crawl queue with specific pages (e.g. all department sub-pages).
    """
    seed_urls = (body.seed_urls if body else None) or []

    async def run_crawl_task():
        from app.models.database import async_session
        from app.services.ingestion_pipeline import crawl_and_ingest
        async with async_session() as db:
            logger.info(f"Starting background crawl | seed_urls={len(seed_urls)} | max_pages={max_pages}")
            await crawl_and_ingest(db, base_url=url, max_pages=max_pages, seed_urls=seed_urls or None)

    background_tasks.add_task(run_crawl_task)
    return {"status": "accepted", "message": f"Crawler started | {len(seed_urls)} seed URLs queued"}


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

