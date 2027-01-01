"""
Ingestion Pipeline — Full orchestrator for data processing.

Orchestrates: Crawl → Extract → Classify → Chunk → Embed → Store

Replaces document_processor.py + web_scraper.py with a unified pipeline.
Handles both crawled web pages and uploaded documents.
"""

import os
import csv
import uuid
import time
import hashlib
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text

from app.config import get_settings
from app.models.database import Document, DocumentChunk
from app.services.crawler_service import SmartCrawler
from app.services.pdf_service import extract_text
from app.services.page_classifier import classify_page
from app.services.chunking_service import semantic_chunk
from app.services.embeddings import generate_embeddings_batch
from app.services.pgvector_store import get_pgvector_store
from app.celery_app import enqueue_graph_extraction

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Document Ingestion (file uploads) ────────────────────

async def ingest_document(
    db: AsyncSession,
    file_path: str,
    document_id: str,
    filename: str,
    category: Optional[str] = None,
    source_url: Optional[str] = None,
    trust_score: float = 0.75,
    source_type: str = "uploaded",
) -> int:
    """
    Full ingestion pipeline for an uploaded document.

    Steps: Extract → Classify → Chunk → Embed → Store in pgvector
    Returns: number of chunks indexed

    trust_score / source_type default to the "uploaded" tier (0.75) but can be
    overridden — e.g. PDFs discovered on the official site during a crawl.
    """
    # Step 1: Extract text
    logger.info(f"Extracting text from {filename}")
    raw_text = extract_text(file_path)
    if not raw_text or len(raw_text.strip()) < 20:
        logger.warning(f"Insufficient text from {filename}")
        return 0

    # Step 2: Classify
    classification = classify_page(
        url=source_url or "",
        text=raw_text,
        filename=filename,
    )
    final_category = category or classification["category"]

    # Ensure the parent Document record in DB also has its category set
    doc_record = await db.get(Document, document_id)
    if doc_record and not doc_record.category:
        doc_record.category = final_category

    # Step 3: Semantic chunking
    chunks = semantic_chunk(raw_text)
    if not chunks:
        return 0
    logger.info(f"Split {filename} into {len(chunks)} semantic chunks")

    # Step 4: Generate embeddings (fall back cleanly to keyword/metadata indexing if Ollama offline)
    try:
        embeddings = await generate_embeddings_batch(chunks)
        logger.info(f"Generated {len(embeddings)} embeddings for {filename}")
    except Exception as emb_err:
        logger.warning(f"Ollama embeddings unavailable during ingest of {filename} ({emb_err}) — indexing without vectors")
        embeddings = None

    # Step 5: Store in pgvector
    store = get_pgvector_store()
    metadata = [
        {
            "document_id": document_id,
            "filename": filename,
            "chunk_index": i,
            "category": final_category,
            "source_url": source_url or "",
            "trust_score": trust_score,
            "source_type": source_type,
        }
        for i in range(len(chunks))
    ]

    count = await store.add_chunks(db, chunks, embeddings, metadata)
    logger.info(f"Indexed {count} chunks from {filename}")
    return count


# ── Local Directory Sweep (data/documents/) ──────────────

def _infer_folder_category(path_obj: Path, base_dir: Path, text: str) -> str:
    """Map folder structure (e.g. Admission, Training_and_Placement) + text to canonical RAG category."""
    try:
        rel_parts = [p.lower() for p in path_obj.relative_to(base_dir).parts[:-1]]
    except Exception:
        rel_parts = [p.lower() for p in path_obj.parts[:-1]]
    joined = "/".join(rel_parts)
    fname_lower = path_obj.name.lower()

    if "placement" in joined or "training" in joined:
        return "placement"
    if "admission" in joined:
        return "admissions"
    if "hostel" in joined or "hostel" in fname_lower:
        return "hostel"
    if "faculty" in joined or "faculties" in fname_lower:
        return "faculty"
    if "r&d" in joined or "research" in joined:
        return "research"
    if "administration" in joined:
        return "administration"
    if "student_life" in joined:
        return "student_life"
    if "academic" in joined or "courses" in joined or "school" in joined or "centre" in joined:
        return "academics"
    if "about" in joined:
        return "general"
    return classify_page(url=str(path_obj), text=text, filename=path_obj.name)["category"]


def _extract_official_portal_url(text: str, fallback_url: str) -> str:
    """Extract first official mitsgwalior.in URL declared inside a curated corpus file."""
    import re
    m = re.search(r"https?://(?:web\.|www\.)?mitsgwalior\.in[^\s\)\"'>]*", text or "")
    if m:
        return m.group(0).rstrip(".,;:")
    return fallback_url


async def _load_bundled_corpus_pages(max_items: Optional[int] = None) -> List[Dict]:
    """Load curated repo corpus (dept_faculties_labs.md, 207 categorized docs, web snapshot)."""
    import json

    corpus_root = Path(__file__).resolve().parent.parent / "bundled_corpus"
    pages: List[Dict] = []
    seen_urls: set = set()

    snapshot_file = corpus_root / "web_crawl_snapshot.json"
    if snapshot_file.exists():
        try:
            snap = json.loads(snapshot_file.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(snap, list):
                for item in snap:
                    url = (item.get("url") or "").strip()
                    txt = (item.get("text") or "").strip()
                    if url and len(txt) >= 80 and url not in seen_urls:
                        seen_urls.add(url)
                        pages.append({
                            "url": url,
                            "title": (item.get("title") or url)[:300],
                            "text": txt,
                            "source_type": "web_crawl",
                        })
        except Exception as e:
            logger.warning(f"Failed reading bundled web_crawl_snapshot.json: {e}")

    fac_file = corpus_root / "dept_faculties_labs.md"
    if fac_file.exists():
        try:
            txt = fac_file.read_text(encoding="utf-8", errors="ignore").strip()
            if len(txt) >= 80:
                pages.append({
                    "url": "https://web.mitsgwalior.in/departments/faculties-labs",
                    "title": "MITS Department Faculties & Laboratories",
                    "text": txt,
                    "category_override": "faculty",
                    "trust_override": 0.95,
                    "source_type": "golden_knowledge",
                })
        except Exception as e:
            logger.warning(f"Failed reading bundled dept_faculties_labs.md: {e}")

    docs_dir = corpus_root / "documents"
    if docs_dir.exists():
        for file_path in sorted(docs_dir.rglob("*")):
            if max_items and len(pages) >= max_items:
                break
            if not file_path.is_file() or file_path.suffix.lower() not in {".txt", ".md"}:
                continue
            try:
                txt = file_path.read_text(encoding="utf-8", errors="ignore").strip()
                if len(txt) < 50:
                    continue
                rel_posix = file_path.relative_to(docs_dir).as_posix()
                cat = _infer_folder_category(file_path, docs_dir, txt)
                portal_url = _extract_official_portal_url(txt, f"bundled://documents/{rel_posix}")
                # Ensure unique per-file source URL while preserving link display in title
                unique_url = f"{portal_url}#{rel_posix}" if portal_url.startswith("http") else portal_url
                first_line = next((ln.strip() for ln in txt.splitlines() if ln.strip()), file_path.stem)
                display_title = f"{first_line[:120]} ({rel_posix})" if len(first_line) < 90 else f"{file_path.stem} ({rel_posix})"
                pages.append({
                    "url": unique_url,
                    "title": display_title[:300],
                    "text": txt,
                    "category_override": cat,
                    "trust_override": 0.92,
                    "source_type": "web_crawl",
                })
            except Exception as e:
                logger.warning(f"Skipped bundled doc {file_path}: {e}")

    if max_items:
        return pages[:max_items]
    return pages


async def ingest_local_documents(
    db: AsyncSession,
    directory: Optional[str] = None,
    category: Optional[str] = None,
) -> Dict:
    """
    Recursively ingest every supported file sitting in a local directory (default: UPLOAD_DIR).

    Maps subfolder names (e.g. Admission, Training_and_Placement, Academic) cleanly to categories.
    Idempotent: files whose content hash already exists in `documents.metadata_json->>'content_hash'`
    are skipped.

    Returns: {files_ingested, files_skipped, chunks_indexed}
    """
    directory = directory or settings.UPLOAD_DIR
    dir_path = Path(directory)
    if not dir_path.exists():
        logger.warning(f"Local documents directory not found: {directory}")
        return {"files_ingested": 0, "files_skipped": 0, "chunks_indexed": 0}

    ingested = skipped = total_chunks = 0

    for file_path in sorted(dir_path.rglob("*")):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in settings.ALLOWED_EXTENSIONS:
            continue

        content = file_path.read_bytes()
        content_hash = hashlib.md5(content).hexdigest()
        resolved_category = category or _infer_folder_category(
            file_path, dir_path, content.decode("utf-8", errors="ignore")[:600]
        )

        # Dedup by content hash
        existing = await db.execute(
            select(func.count(Document.id)).where(
                Document.metadata_json.op("->>")(text("'content_hash'")) == content_hash
            )
        )
        if (existing.scalar() or 0) > 0:
            logger.debug(f"Skipping already-ingested file: {file_path.name}")
            skipped += 1
            continue

        document_id = str(uuid.uuid4())
        doc = Document(
            id=document_id,
            filename=file_path.name,
            file_type=file_path.suffix[1:].lower(),
            file_size=len(content),
            category=resolved_category,
            source_url=str(file_path),
            status="processing",
            metadata_json={"content_hash": content_hash, "source_type": "uploaded"},
        )
        db.add(doc)
        await db.flush()

        try:
            count = await ingest_document(
                db, str(file_path), document_id, file_path.name, category=resolved_category,
            )
        except Exception as e:
            logger.error(f"Failed to ingest local file {file_path.name}: {e}")
            count = 0

        doc.status = "indexed" if count else "failed"
        doc.chunk_count = count
        doc.indexed_at = datetime.now(timezone.utc)
        await db.commit()

        if count:
            ingested += 1
            total_chunks += count
            enqueue_graph_extraction(document_id)
        else:
            skipped += 1

    logger.info(
        f"Local sweep of {directory}: {ingested} ingested, {skipped} skipped, "
        f"{total_chunks} chunks"
    )
    return {"files_ingested": ingested, "files_skipped": skipped, "chunks_indexed": total_chunks}


# ── Crawled PDF Ingestion ────────────────────────────────

async def ingest_pdf_url(
    db: AsyncSession,
    url: str,
    category: Optional[str] = None,
    trust_score: float = 0.85,
    source_type: str = "uploaded",
) -> int:
    """
    Download a single PDF by URL and run it through the document pipeline.

    Used to ingest PDFs the crawler discovers (notices, syllabi, ordinances) —
    content that was previously collected as `pdf_urls` but never ingested.
    Idempotent: a PDF whose `source_url` already exists is skipped.
    """
    existing = await db.execute(
        select(func.count(Document.id)).where(Document.source_url == url)
    )
    if (existing.scalar() or 0) > 0:
        logger.debug(f"Skipping already-ingested PDF: {url}")
        return 0

    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=True, verify=False) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            content = resp.content
    except Exception as e:
        logger.warning(f"Failed to download PDF {url}: {e}")
        return 0

    if not content or len(content) < 100:
        logger.warning(f"Empty/short PDF skipped: {url}")
        return 0

    document_id = str(uuid.uuid4())
    display_name = url.rsplit("/", 1)[-1] or f"{document_id}.pdf"
    if not display_name.lower().endswith(".pdf"):
        display_name += ".pdf"

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    file_path = os.path.join(settings.UPLOAD_DIR, f"{document_id}.pdf")
    with open(file_path, "wb") as f:
        f.write(content)

    content_hash = hashlib.md5(content).hexdigest()
    doc = Document(
        id=document_id,
        filename=display_name,
        file_type="pdf",
        file_size=len(content),
        category=category,
        source_url=url,
        status="processing",
        metadata_json={"content_hash": content_hash, "source_type": source_type},
    )
    db.add(doc)
    await db.flush()

    try:
        count = await ingest_document(
            db, file_path, document_id, display_name,
            category=category, source_url=url,
            trust_score=trust_score, source_type=source_type,
        )
    except Exception as e:
        logger.error(f"Failed to ingest PDF {url}: {e}")
        count = 0

    doc.status = "indexed" if count else "failed"
    doc.chunk_count = count
    doc.indexed_at = datetime.now(timezone.utc)
    await db.commit()

    if count:
        enqueue_graph_extraction(document_id)
    return count


async def ingest_pdf_urls(
    db: AsyncSession,
    urls: List[str],
    category: Optional[str] = None,
    trust_score: float = 0.85,
    source_type: str = "uploaded",
    max_pdfs: Optional[int] = None,
) -> Dict:
    """Batch-download and ingest a list of PDF URLs (deduped). Returns summary stats."""
    unique_urls = list(dict.fromkeys(urls))  # preserve order, drop dupes
    if max_pdfs:
        unique_urls = unique_urls[:max_pdfs]

    ingested = skipped = total_chunks = 0
    for url in unique_urls:
        count = await ingest_pdf_url(db, url, category, trust_score, source_type)
        if count > 0:
            ingested += 1
            total_chunks += count
        else:
            skipped += 1

    logger.info(
        f"PDF ingestion: {ingested} ingested, {skipped} skipped "
        f"(of {len(unique_urls)} URLs), {total_chunks} chunks"
    )
    return {"pdfs_ingested": ingested, "pdfs_skipped": skipped, "chunks_indexed": total_chunks}


# ── Curated Knowledge Base Upload ────────────────────────

async def ingest_markdown_file(
    db: AsyncSession, 
    text: str, 
    filename: str, 
    source: str = "manual_upload",
    category: str = "general",
) -> int:
    """
    Ingest a curated, pre-cleaned Markdown file (Golden Knowledge).

    These files bypass extraction/classification and receive the maximum
    trust_score of 1.0, guaranteeing they surface above crawled pages
    during hybrid retrieval and cross-encoder reranking.

    Args:
        text:     Full Markdown/text content
        filename: Display filename for citations
        source:   Source identifier (e.g. 'manual_upload', 'seed_faqs')
        category: Knowledge category tag (e.g. 'admissions', 'placements')
    """
    # 1. Semantic chunking (use 5000 for golden knowledge so complete Q&As, faculty lists, lab lists, and tables stay atomic)
    chunk_size = 5000 if source == "golden_knowledge_md" else None
    chunks = semantic_chunk(text, max_chunk_size=chunk_size)
    if not chunks:
        return 0
    logger.info(f"Split curated knowledge '{filename}' into {len(chunks)} chunks")

    # 2. Embed all chunks (fall back cleanly to keyword/metadata indexing if Ollama offline)
    try:
        embeddings = await generate_embeddings_batch(chunks)
    except Exception as emb_err:
        logger.warning(f"Ollama embeddings unavailable during golden ingest '{filename}' ({emb_err}) — indexing text without vectors")
        embeddings = None

    # 3. Create document record (trust = 1.0 — manually verified)
    store = get_pgvector_store()
    document_id = str(uuid.uuid4())
    content_hash = hashlib.md5(text.encode()).hexdigest()

    doc = Document(
        id=document_id,
        filename=filename,
        file_type="md",
        file_size=len(text),
        chunk_count=len(chunks),
        category=category,
        source_url=source,
        status="indexed",
        metadata_json={
            "trust_score": 1.0,
            "source_type": "golden_knowledge",
            "content_hash": content_hash,
        },
    )
    db.add(doc)

    # 4. Chunk metadata — golden knowledge marker
    metadata = [
        {
            "document_id": document_id,
            "filename": filename,
            "chunk_index": i,
            "category": category,
            "source_url": source,
            "trust_score": 1.0,            # ← highest trust, will be boosted in RRF
            "source_type": "golden_knowledge",
        }
        for i in range(len(chunks))
    ]

    # 5. Bulk insert into pgvector
    count = await store.add_chunks(db, chunks, embeddings, metadata)
    await db.commit()
    logger.info(f"Golden knowledge ingested: {count} chunks from '{filename}' (trust=1.0)")

    # Build the knowledge graph for this document in the background (non-blocking).
    enqueue_graph_extraction(document_id)
    return count


# ── Golden Knowledge Seeding (shared) ────────────────────

def _project_root() -> Path:
    """Repo root, derived from UPLOAD_DIR (=<root>/data/documents)."""
    return Path(settings.UPLOAD_DIR).resolve().parent.parent


def faq_csv_to_markdown(csv_path: Path) -> str:
    """
    Convert an FAQ CSV (question, answer, category[, priority]) into a
    category-grouped markdown document. Returns "" if the file is missing/empty.

    Single source of truth for the CSV→markdown conversion previously duplicated
    across main.py startup, the reseed endpoint, and the seed script.
    """
    csv_path = Path(csv_path)
    if not csv_path.exists():
        return ""
    rows = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            q = (row.get("question") or "").strip().strip('"')
            a = (row.get("answer") or "").strip().strip('"')
            cat = (row.get("category") or "General").strip()
            if q and a:
                rows.append((cat, q, a))
    if not rows:
        return ""
    lines = ["# MITS Gwalior — Verified FAQ Knowledge Base\n"]
    current = None
    for cat, q, a in sorted(rows, key=lambda x: x[0]):
        if cat != current:
            lines.append(f"\n## {cat}\n")
            current = cat
        lines.append(f"\n**Q: {q}**\n\nA: {a}\n")
    return "\n".join(lines)


async def seed_golden_knowledge_from_files(
    db: AsyncSession, project_root: Optional[str] = None, *, force: bool = False,
) -> int:
    """
    Seed golden knowledge (trust 1.0) from `mits_faqs.csv` + `data/golden_knowledge.md`.

    Idempotent: unless `force`, it no-ops when golden chunks already exist. Callers
    that want a clean reseed should DELETE existing golden chunks first, then call
    with force=True. Returns the number of chunks seeded.

    This is the single implementation used by app startup, the admin reseed
    endpoint, the seed script, and the full-ingest orchestrator.
    """
    root = Path(project_root) if project_root else _project_root()
    bundled_seed_dir = Path(__file__).resolve().parent.parent.parent / "data" / "seed"

    if not force:
        existing = await db.execute(
            select(func.count(DocumentChunk.id)).where(
                DocumentChunk.source_type == "golden_knowledge"
            )
        )
        if (existing.scalar() or 0) > 0:
            logger.info("Golden knowledge already present — skipping seed")
            return 0

    seeded = 0
    faq_candidates = [root / "mits_faqs.csv", bundled_seed_dir / "mits_faqs.csv"]
    faq_path = next((p for p in faq_candidates if p.exists()), None)
    if faq_path is not None:
        md = faq_csv_to_markdown(faq_path)
        if md:
            seeded += await ingest_markdown_file(
                db, md, "MITS_Verified_FAQ_Knowledge_Base.md",
                source="seed_faqs_csv", category="faq",
            )

    golden_candidates = [
        root / "data" / "golden_knowledge.md",
        bundled_seed_dir / "golden_knowledge.md",
    ]
    golden_md = next((p for p in golden_candidates if p.exists()), None)
    if golden_md is not None:
        seeded += await ingest_markdown_file(
            db, golden_md.read_text(encoding="utf-8"), "MITS_Golden_Knowledge_Base.md",
            source="golden_knowledge_md", category="general",
        )
    logger.info(f"Golden knowledge seeded: {seeded} chunks")
    return seeded


# ── Website Crawl + Ingest ───────────────────────────────

async def _ingest_crawled_page(db: AsyncSession, page: Dict) -> Dict[str, Any]:
    """Classify, chunk, deduplicate, store, and immediately commit a single crawled page."""
    classification = classify_page(url=page["url"], text=page["text"])
    resolved_category = page.get("category_override") or classification["category"]
    resolved_trust = float(page.get("trust_override") or classification["trust_score"])
    resolved_source_type = page.get("source_type") or "web_crawl"

    full_text = ""
    if page.get("title"):
        full_text += f"{page['title']}\n\n"
    full_text += page["text"]

    chunks = semantic_chunk(full_text)
    if not chunks:
        return {"status": "skipped_empty", "chunks": 0}

    content_hash = hashlib.md5(full_text[:500].encode()).hexdigest()
    existing = await db.execute(
        select(func.count(Document.id)).where(
            Document.metadata_json.op("->>")(text("'content_hash'")) == content_hash
        )
    )
    if (existing.scalar() or 0) > 0:
        logger.debug(f"Skipping duplicate page: {page.get('url', '?')}")
        return {"status": "duplicate", "chunks": 0}

    try:
        embeddings = await generate_embeddings_batch(chunks)
    except Exception:
        embeddings = None

    doc_id = str(uuid.uuid4())
    page_title = page.get("title") or page["url"]

    doc = Document(
        id=doc_id,
        filename=page_title[:500],
        file_type="md" if str(page.get("url", "")).endswith(".md") else "html",
        file_size=len(page["text"]),
        chunk_count=len(chunks),
        category=resolved_category,
        source_url=page["url"],
        status="indexed",
        metadata_json={
            "trust_score": resolved_trust,
            "department": classification["department"],
            "source_type": resolved_source_type,
            "page_type": classification["source_type"],
            "content_hash": content_hash,
        },
    )
    db.add(doc)

    store = get_pgvector_store()
    metadata = [
        {
            "document_id": doc_id,
            "filename": page_title[:500],
            "chunk_index": i,
            "category": resolved_category,
            "source_url": page["url"],
            "trust_score": resolved_trust,
            "source_type": resolved_source_type,
        }
        for i in range(len(chunks))
    ]

    count = await store.add_chunks(db, chunks, embeddings, metadata)
    await db.commit()
    return {
        "status": "indexed",
        "doc_id": doc_id,
        "title": page_title,
        "chunks": count,
    }


async def crawl_and_ingest(
    db: AsyncSession,
    base_url: str = None,
    max_pages: int = None,
    seed_urls: List[str] = None,
    track_progress: bool = False,
) -> Dict:
    """
    Full pipeline: Crawl MITS website → Extract → Classify → Chunk → Embed → Store in real time per page.

    Returns stats about the crawl.
    """
    from app.services.crawl_progress import crawl_tracker

    start = time.time()
    total_chunks = 0
    pages_processed = 0
    duplicates_skipped = 0
    ingest_errors = 0
    ingested_doc_ids: List[str] = []
    crawler_ref: List[SmartCrawler] = []

    def _on_crawler_progress(update: Dict) -> None:
        if not track_progress:
            return
        evt = update.pop("event", None)
        if evt:
            crawl_tracker.add_event(evt[0], evt[1])
        if crawl_tracker.cancel_requested and update.get("status") == "crawling":
            update["status"] = "cancelling"
        crawl_tracker.update(**update)

    async def _on_scraped_page(page: Dict) -> None:
        nonlocal total_chunks, pages_processed, duplicates_skipped, ingest_errors
        try:
            res = await _ingest_crawled_page(db, page)
            status = res["status"]
            if status == "indexed":
                count = res["chunks"]
                total_chunks += count
                pages_processed += 1
                ingested_doc_ids.append(res["doc_id"])
                if track_progress:
                    crawl_tracker.update(
                        pages_ingested=pages_processed,
                        chunks_indexed=total_chunks,
                    )
                    crawl_tracker.add_event(
                        "success",
                        f"Saved to DB '{res['title'][:50]}' (+{count} chunks, total {total_chunks})",
                    )
                logger.info(
                    f"Real-time stored page {pages_processed}: '{res['title'][:60]}' "
                    f"({count} chunks, total={total_chunks})"
                )
            elif status == "duplicate":
                duplicates_skipped += 1
                if track_progress:
                    crawl_tracker.update(duplicates_skipped=duplicates_skipped)
        except Exception as e:
            ingest_errors += 1
            try:
                await db.rollback()
            except Exception:
                pass
            if track_progress:
                err_base = len(crawler_ref[0].errors) if crawler_ref else 0
                crawl_tracker.update(errors_count=err_base + ingest_errors)
                crawl_tracker.add_event("warn", f"Failed saving {page.get('url', '?')}: {e}")
            logger.error(f"Error ingesting page {page.get('url', '?')}: {e}")

    # Step 1: Crawl + stream every valid page immediately into PostgreSQL
    crawler = SmartCrawler(
        base_url=base_url,
        max_pages=max_pages,
        seed_urls=seed_urls,
        on_progress=_on_crawler_progress if track_progress else None,
        should_cancel=(lambda: crawl_tracker.cancel_requested) if track_progress else None,
        on_page=_on_scraped_page,
    )
    crawler_ref.append(crawler)
    pages = await crawler.crawl()

    if not pages:
        network_blocked = any(
            "Timeout" in (err.get("error") or "") or "ConnectError" in (err.get("error") or "")
            for err in (crawler.errors or [])
        )
        if network_blocked and not (track_progress and crawl_tracker.cancel_requested):
            bundled_pages = await _load_bundled_corpus_pages(max_items=max_pages)
            if bundled_pages:
                if track_progress:
                    crawl_tracker.update(
                        status="ingesting",
                        phase="Campus server unreachable from cloud IP — streaming bundled MITS corpus into PostgreSQL...",
                        pages_to_ingest=len(bundled_pages),
                        queue_remaining=0,
                        discovered_total=len(bundled_pages),
                    )
                    crawl_tracker.add_event(
                        "warn",
                        f"Live site timed out from cloud IP — loading {len(bundled_pages)} bundled MITS documents into PostgreSQL...",
                    )
                for idx, bpage in enumerate(bundled_pages, start=1):
                    if track_progress and crawl_tracker.cancel_requested:
                        break
                    if track_progress:
                        crawl_tracker.update(
                            scraped_count=idx,
                            visited_count=idx,
                            phase=f"Saving bundled corpus ({idx}/{len(bundled_pages)}): {bpage['title'][:50]}",
                            current_url=bpage["url"],
                        )
                    await _on_scraped_page(bpage)
                pages = bundled_pages

        if not pages:
            if track_progress:
                last_err = crawler.errors[-1]["error"] if crawler.errors else None
                phase_msg = (
                    f"No readable pages returned ({last_err})"
                    if last_err
                    else "No new readable HTML pages returned."
                )
                crawl_tracker.finish(
                    status="cancelled" if crawl_tracker.cancel_requested else ("failed" if last_err else "completed"),
                    phase=None if crawl_tracker.cancel_requested else phase_msg,
                    error_message=last_err,
                )
            return {"status": "empty", "pages_processed": 0, "chunks_indexed": 0}

    # Queue graph extraction per ingested page after crawl commits complete
    for doc_id in ingested_doc_ids:
        enqueue_graph_extraction(doc_id)

    elapsed = round(time.time() - start, 1)
    result = {
        "status": "cancelled" if (track_progress and crawl_tracker.cancel_requested) else "completed",
        "pages_processed": pages_processed,
        "chunks_indexed": total_chunks,
        "duplicates_skipped": duplicates_skipped,
        "pdf_urls_found": len(crawler.pdf_urls),
        "pdf_urls": list(dict.fromkeys(crawler.pdf_urls)),
        "errors": len(crawler.errors) + ingest_errors,
        "elapsed_seconds": elapsed,
    }
    logger.info(
        f"Crawl+Ingest complete: {pages_processed} pages, {total_chunks} chunks, "
        f"{result['pdf_urls_found']} PDFs found, {result['errors']} errors ({elapsed}s)"
    )
    try:
        from app.models.database import CrawlLog
        summary_msg = (
            f"Added {total_chunks} new chunk(s) from {pages_processed} page(s)"
            if total_chunks > 0
            else f"No new updates ({len(pages)} page(s) checked, {duplicates_skipped} unchanged)"
        )
        db.add(CrawlLog(
            trigger="scheduled_or_manual",
            pages_processed=pages_processed,
            chunks_indexed=total_chunks,
            errors=result["errors"],
            elapsed_seconds=elapsed,
            summary=summary_msg,
        ))
        await db.commit()
    except Exception as log_err:
        logger.warning(f"Failed to save CrawlLog: {log_err}")

    if track_progress:
        crawl_tracker.finish(status=result["status"])

    return result


# ── Reindex All ──────────────────────────────────────────

async def reindex_all(db: AsyncSession, batch_size: int = 128) -> int:
    """
    Re-embed every existing chunk in place: recompute each chunk's vector from its
    stored `chunk_text`, leaving text, trust_score, source_type and metadata intact.

    This is the correct, non-destructive meaning of "reindex" — used after an
    embedding-model change. It replaces the previous implementation, which:
      - built file paths from `doc.filename` (uploads are saved as `{uuid}{ext}`, so
        no file was ever found), and
      - re-ingested every document (golden, web) as trust-0.75 `uploaded`,
        corrupting trust scores and wiping golden/crawl chunks that can't be rebuilt
        from disk.

    Returns the number of chunks re-embedded.
    """
    result = await db.execute(select(DocumentChunk).order_by(DocumentChunk.id))
    chunks = result.scalars().all()
    if not chunks:
        logger.info("Reindex: no chunks to re-embed")
        return 0

    total = 0
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i:i + batch_size]
        embeddings = await generate_embeddings_batch([c.chunk_text for c in batch])
        for chunk, emb in zip(batch, embeddings):
            chunk.embedding = emb.tolist() if hasattr(emb, "tolist") else list(emb)
        await db.commit()
        total += len(batch)
        logger.info(f"Reindex: re-embedded {total}/{len(chunks)} chunks")

    logger.info(f"Reindex complete: {total} chunks re-embedded")
    return total
