"""
Document Management API.
Handles file uploads, fetching document status, and reindexing via the new pipeline.
"""

import os
import uuid
import hashlib
import logging
from typing import List, Optional
from pathlib import Path

from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, text

from datetime import datetime, timezone
from app.models.schemas import DocumentUploadResponse, DocumentListResponse, DocumentInfo, ReindexRequest, ReindexResponse
from app.models.database import get_db, Document, DocumentChunk
from app.services.fallback_store import get_seed_documents, is_db_connection_error
from app.services.ingestion_pipeline import ingest_document, reindex_all
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()
router = APIRouter(prefix="/api/documents", tags=["Documents"])

# Ensure upload directory exists
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)


async def process_document_background(
    file_path: str,
    document_id: str,
    filename: str,
    category: Optional[str] = None,
    source_url: Optional[str] = None,
):
    """Background task to process and index a document."""
    from app.models.database import async_session
    async with async_session() as db:
        try:
            logger.info(f"Starting background processing for {filename}")
            # Update status to processing
            doc = await db.get(Document, document_id)
            if doc:
                doc.status = "processing"
                await db.commit()

            # Run full ingestion pipeline
            count = await ingest_document(
                db=db,
                file_path=file_path,
                document_id=document_id,
                filename=filename,
                category=category,
                source_url=source_url,
            )

            # Update final status
            doc = await db.get(Document, document_id)
            if doc:
                doc.status = "indexed"
                doc.chunk_count = count
                from datetime import datetime, timezone
                doc.indexed_at = datetime.now(timezone.utc)
                await db.commit()
                logger.info(f"Successfully indexed {filename} with {count} chunks")

                # Kick off knowledge-graph extraction now that chunks are committed.
                from app.celery_app import enqueue_graph_extraction
                enqueue_graph_extraction(document_id)

        except Exception as e:
            logger.error(f"Failed to process document {filename}: {e}", exc_info=True)
            doc = await db.get(Document, document_id)
            if doc:
                doc.status = "failed"
                await db.commit()


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    category: Optional[str] = Form(None),
    source_url: Optional[str] = Form(None),
):
    """Upload a document and queue it for processing via the ingestion pipeline."""
    # Validate extension
    ext = Path(file.filename).suffix.lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Unsupported file type. Allowed: {settings.ALLOWED_EXTENSIONS}")

    # Read file content and validate size
    content = await file.read()
    file_size = len(content)
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if file_size > max_size:
        raise HTTPException(400, f"File too large. Maximum size is {settings.MAX_UPLOAD_SIZE_MB}MB.")

    content_hash = hashlib.md5(content).hexdigest()

    from app.models.database import async_session
    async with async_session() as db:
        # ── Dedup: skip re-ingesting a byte-identical file ──
        dup = (await db.execute(
            select(Document).where(
                Document.metadata_json.op("->>")(text("'content_hash'")) == content_hash
            )
        )).scalars().first()
        if dup:
            logger.info(f"Duplicate upload skipped ({file.filename} == {dup.filename})")
            return DocumentUploadResponse(
                id=dup.id,
                filename=dup.filename,
                status=dup.status,
                chunk_count=dup.chunk_count or 0,
                message="An identical file has already been ingested; skipped re-processing.",
            )

        # Save file
        document_id = str(uuid.uuid4())
        safe_filename = f"{document_id}{ext}"
        file_path = os.path.join(settings.UPLOAD_DIR, safe_filename)
        with open(file_path, "wb") as f:
            f.write(content)

        # Create database record
        doc = Document(
            id=document_id,
            filename=file.filename,
            file_type=ext[1:],
            file_size=file_size,
            category=category,
            source_url=source_url,
            status="pending",
            metadata_json={"content_hash": content_hash, "source_type": "uploaded"},
        )
        db.add(doc)
        await db.commit()

    # Queue background processing
    background_tasks.add_task(
        process_document_background,
        file_path=file_path,
        document_id=document_id,
        filename=file.filename,
        category=category,
        source_url=source_url,
    )

    return DocumentUploadResponse(
        id=document_id,
        filename=file.filename,
        status="pending",
        chunk_count=0,
        message="Document uploaded successfully and queued for processing.",
    )


@router.get("/", response_model=DocumentListResponse)
@router.get("", response_model=DocumentListResponse, include_in_schema=False)
async def list_documents(
    skip: int = 0,
    limit: int = 50,
    category: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """List all uploaded documents."""
    try:
        query = select(Document).order_by(desc(Document.uploaded_at))
        count_query = select(func.count(Document.id))

        if category:
            query = query.where(Document.category == category)
            count_query = count_query.where(Document.category == category)

        query = query.offset(skip).limit(limit)

        result = await db.execute(query)
        count_result = await db.execute(count_query)

        documents = result.scalars().all()
        total = count_result.scalar() or 0

        return DocumentListResponse(
            documents=[DocumentInfo(**doc.__dict__) for doc in documents],
            total=total,
        )
    except Exception as e:
        if not is_db_connection_error(e):
            raise
        try:
            await db.rollback()
        except Exception:
            pass
        now_dt = datetime.now(timezone.utc)
        seed_docs = [
            DocumentInfo(
                id=d["id"],
                filename=d["filename"],
                file_type="csv" if d["filename"].endswith(".csv") else "md",
                file_size=0,
                chunk_count=d["chunk_count"],
                category=d["category"],
                source_url="https://web.mitsgwalior.in",
                status="indexed",
                uploaded_at=now_dt,
                indexed_at=now_dt,
            )
            for d in get_seed_documents()
            if not category or d["category"] == category
        ]
        return DocumentListResponse(
            documents=seed_docs[skip : skip + limit],
            total=len(seed_docs),
        )


@router.delete("/{document_id}")
async def delete_document(
    document_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Delete a document and its indexed chunks."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")

    # The chunks will be deleted automatically due to the CASCADE constraint on the foreign key
    # but we can explicitly call the vector store to be safe if we want.
    from app.services.pgvector_store import get_pgvector_store
    store = get_pgvector_store()
    await store.delete_by_document_id(db, document_id)

    # Delete file from disk
    ext = f".{doc.file_type}"
    file_path = os.path.join(settings.UPLOAD_DIR, f"{document_id}{ext}")
    if os.path.exists(file_path):
        os.remove(file_path)

    await db.delete(doc)
    await db.commit()

    return {"status": "ok", "message": "Document deleted"}


@router.get("/{document_id}/chunks")
async def get_document_chunks(
    document_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Fetch all text chunks for a given document (for admin inspection)."""
    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")

    result = await db.execute(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)
    )
    chunks = result.scalars().all()

    return {
        "document_id": document_id,
        "filename": doc.filename,
        "total_chunks": len(chunks),
        "chunks": [
            {
                "id": c.id,
                "chunk_index": c.chunk_index,
                "chunk_text": c.chunk_text,
                "trust_score": c.trust_score,
                "source_type": c.source_type,
                "source_url": c.source_url,
            }
            for c in chunks
        ],
    }




@router.post("/reindex", response_model=ReindexResponse)
async def reindex_documents(
    request: ReindexRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Reindex documents (all or specific ones)."""
    if request.document_ids:
        # Reindex specific docs
        raise HTTPException(501, "Selective reindexing not yet implemented.")
    else:
        # Reindex all
        async def background_reindex():
            from app.models.database import async_session
            async with async_session() as session:
                await reindex_all(session)

        background_tasks.add_task(background_reindex)
        return ReindexResponse(
            status="accepted",
            documents_processed=0,
            message="Full reindex started in background.",
        )
