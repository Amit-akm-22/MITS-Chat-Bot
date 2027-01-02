"""
Fast, idempotent bulk sync from local Docker PostgreSQL (documents, 768-dim pgvector
chunks, curated FAQs) into a remote PostgreSQL/Neon database.

Uses a single upfront null-vector index check plus batched Core INSERTs so syncing
thousands of chunks over high-latency cloud connections completes in ~30-90 seconds
rather than tens of minutes.

Usage (inside running mits-backend Docker container):
    docker exec -e TARGET_DATABASE_URL="postgresql://..." mits-backend python -m app.services.sync_to_neon
    docker exec mits-backend python -m app.services.sync_to_neon --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.database import (
    Document,
    DocumentChunk,
    FAQEntry,
    _build_async_engine_config,
)


def _normalize_target_args(raw_url: str) -> tuple[str, dict]:
    url, args = _build_async_engine_config(raw_url)
    args["timeout"] = 30
    return url, args


def _chunk_to_row(ch: DocumentChunk, target_doc_id: str, now_dt: datetime, preserve_id: bool) -> Dict[str, Any]:
    return {
        "id": ch.id if preserve_id else str(uuid.uuid4()),
        "document_id": target_doc_id,
        "chunk_text": ch.chunk_text,
        "chunk_index": ch.chunk_index,
        "category": ch.category,
        "source_url": ch.source_url,
        "filename": ch.filename,
        "embedding": list(ch.embedding) if ch.embedding is not None else None,
        "trust_score": ch.trust_score,
        "source_type": ch.source_type,
        "rl_reward": ch.rl_reward,
        "rl_positive_count": ch.rl_positive_count,
        "rl_negative_count": ch.rl_negative_count,
        "created_at": ch.created_at or now_dt,
    }


async def _bulk_insert_chunks(
    tgt_db: AsyncSession,
    rows: List[Dict[str, Any]],
    batch_size: int = 120,
) -> None:
    for i in range(0, len(rows), batch_size):
        stmt = pg_insert(DocumentChunk).values(rows[i : i + batch_size]).on_conflict_do_nothing(
            index_elements=["id"]
        )
        await tgt_db.execute(stmt)


async def sync_database(
    source_url: str,
    target_url: Optional[str],
    dry_run: bool = False,
    upgrade_missing_vectors: bool = True,
) -> Dict[str, Any]:
    """Copy documents, vectorized chunks, and FAQs from source_url to target_url in bulk batches."""
    t0 = time.monotonic()
    src_db_url, src_args = _build_async_engine_config(source_url)
    src_engine = create_async_engine(src_db_url, pool_size=3, max_overflow=2, connect_args=src_args)
    src_session_maker = async_sessionmaker(src_engine, class_=AsyncSession, expire_on_commit=False)

    tgt_engine = None
    tgt_session_maker = None
    if not dry_run:
        if not target_url:
            raise ValueError("Provide --target or TARGET_DATABASE_URL (or pass --dry-run).")
        tgt_db_url, tgt_args = _normalize_target_args(target_url)
        tgt_engine = create_async_engine(
            tgt_db_url, pool_size=3, max_overflow=2, pool_pre_ping=True, connect_args=tgt_args
        )
        tgt_session_maker = async_sessionmaker(tgt_engine, class_=AsyncSession, expire_on_commit=False)

    stats = {
        "source_docs": 0,
        "inserted_docs": 0,
        "upgraded_docs": 0,
        "skipped_docs": 0,
        "synced_chunks": 0,
        "synced_faqs": 0,
    }

    try:
        async with src_session_maker() as src_db:
            docs_res = await src_db.execute(select(Document).order_by(Document.uploaded_at.asc()))
            source_docs = list(docs_res.scalars().all())
            stats["source_docs"] = len(source_docs)

            chunks_all_res = await src_db.execute(
                select(DocumentChunk).order_by(DocumentChunk.document_id, DocumentChunk.chunk_index.asc())
            )
            chunks_by_doc: Dict[str, List[DocumentChunk]] = {}
            for ch in chunks_all_res.scalars().all():
                chunks_by_doc.setdefault(ch.document_id, []).append(ch)

            faqs_res = await src_db.execute(select(FAQEntry))
            source_faqs = list(faqs_res.scalars().all())

            if dry_run:
                total_chunks = sum(len(v) for v in chunks_by_doc.values())
                vec_chunks = sum(
                    1 for lst in chunks_by_doc.values() for ch in lst if ch.embedding is not None
                )
                print(
                    f"[DRY RUN] Source ready: {len(source_docs)} docs, "
                    f"{total_chunks} chunks ({vec_chunks} with vectors), {len(source_faqs)} FAQs"
                )
                stats["synced_chunks"] = total_chunks
                stats["synced_faqs"] = len(source_faqs)
                return stats

            assert tgt_session_maker is not None
            async with tgt_session_maker() as tgt_db:
                existing_res = await tgt_db.execute(select(Document))
                existing_docs = list(existing_res.scalars().all())
                by_id = {d.id: d for d in existing_docs}
                by_src = {(d.filename, d.source_url or ""): d for d in existing_docs}
                by_name = {d.filename: d for d in existing_docs}
                by_hash = {
                    (d.metadata_json or {}).get("content_hash"): d
                    for d in existing_docs
                    if isinstance(d.metadata_json, dict) and (d.metadata_json or {}).get("content_hash")
                }

                # Single upfront query for target docs that currently lack embeddings
                null_vec_doc_ids = {
                    row[0]
                    for row in (
                        await tgt_db.execute(
                            select(DocumentChunk.document_id)
                            .where(DocumentChunk.embedding.is_(None))
                            .distinct()
                        )
                    ).all()
                }
                existing_chunk_counts = dict(
                    (
                        await tgt_db.execute(
                            select(DocumentChunk.document_id, func.count(DocumentChunk.id))
                            .group_by(DocumentChunk.document_id)
                        )
                    ).all()
                )

                now_dt = datetime.now(timezone.utc)
                pending_doc_rows: List[Dict[str, Any]] = []
                pending_chunk_rows: List[Dict[str, Any]] = []
                pending_batch_docs = 0

                async def _flush_pending() -> None:
                    nonlocal pending_doc_rows, pending_chunk_rows, pending_batch_docs
                    if pending_doc_rows:
                        doc_stmt = pg_insert(Document).values(pending_doc_rows).on_conflict_do_nothing(
                            index_elements=["id"]
                        )
                        await tgt_db.execute(doc_stmt)
                    if pending_chunk_rows:
                        await _bulk_insert_chunks(tgt_db, pending_chunk_rows, batch_size=120)
                    if pending_doc_rows or pending_chunk_rows:
                        await tgt_db.commit()
                    pending_doc_rows = []
                    pending_chunk_rows = []
                    pending_batch_docs = 0

                for idx, sdoc in enumerate(source_docs, start=1):
                    src_chunks = chunks_by_doc.get(sdoc.id, [])
                    if not src_chunks:
                        stats["skipped_docs"] += 1
                        continue

                    s_hash = (
                        (sdoc.metadata_json or {}).get("content_hash")
                        if isinstance(sdoc.metadata_json, dict)
                        else None
                    )
                    match = (
                        by_id.get(sdoc.id)
                        or (by_hash.get(s_hash) if s_hash else None)
                        or by_src.get((sdoc.filename, sdoc.source_url or ""))
                        or (
                            by_name.get(sdoc.filename)
                            if sdoc.filename in ("MITS_Golden_Knowledge_Base.md", "MITS_Verified_FAQ_Knowledge_Base.md")
                            else None
                        )
                    )

                    if match is not None:
                        needs_upgrade = (
                            upgrade_missing_vectors
                            and (
                                match.id in null_vec_doc_ids
                                or int(existing_chunk_counts.get(match.id, 0)) == 0
                            )
                        )
                        if not needs_upgrade:
                            stats["skipped_docs"] += 1
                            continue

                        await _flush_pending()
                        await tgt_db.execute(
                            delete(DocumentChunk).where(DocumentChunk.document_id == match.id)
                        )
                        up_rows = [_chunk_to_row(ch, match.id, now_dt, preserve_id=False) for ch in src_chunks]
                        await _bulk_insert_chunks(tgt_db, up_rows, batch_size=120)
                        match.chunk_count = len(src_chunks)
                        await tgt_db.commit()
                        null_vec_doc_ids.discard(match.id)
                        stats["upgraded_docs"] += 1
                        stats["synced_chunks"] += len(src_chunks)
                        print(f"[{idx}/{len(source_docs)}] Upgraded vectors: {sdoc.filename[:55]} ({len(src_chunks)} chunks)", flush=True)
                        continue

                    pending_doc_rows.append({
                        "id": sdoc.id,
                        "filename": sdoc.filename,
                        "file_type": sdoc.file_type,
                        "file_size": sdoc.file_size,
                        "chunk_count": len(src_chunks),
                        "category": sdoc.category,
                        "source_url": sdoc.source_url,
                        "status": sdoc.status or "indexed",
                        "metadata_json": sdoc.metadata_json,
                        "uploaded_at": sdoc.uploaded_at or now_dt,
                        "indexed_at": sdoc.indexed_at or now_dt,
                    })
                    for ch in src_chunks:
                        pending_chunk_rows.append(_chunk_to_row(ch, sdoc.id, now_dt, preserve_id=True))

                    by_id[sdoc.id] = sdoc
                    by_src[(sdoc.filename, sdoc.source_url or "")] = sdoc
                    if s_hash:
                        by_hash[s_hash] = sdoc
                    stats["inserted_docs"] += 1
                    stats["synced_chunks"] += len(src_chunks)
                    pending_batch_docs += 1

                    if pending_batch_docs >= 15 or len(pending_chunk_rows) >= 200:
                        await _flush_pending()
                        print(
                            f"[{idx}/{len(source_docs)}] Synced batch -> total synced docs={stats['inserted_docs'] + stats['upgraded_docs']}, chunks={stats['synced_chunks']} ({time.monotonic() - t0:.1f}s)",
                            flush=True,
                        )

                await _flush_pending()

                existing_q = {
                    row[0] for row in (await tgt_db.execute(select(FAQEntry.question))).all()
                }
                faq_rows = []
                for faq in source_faqs:
                    if faq.question not in existing_q:
                        faq_rows.append({
                            "id": faq.id,
                            "question": faq.question,
                            "answer": faq.answer,
                            "category": faq.category,
                            "priority": faq.priority,
                            "is_active": faq.is_active,
                        })
                        existing_q.add(faq.question)
                        stats["synced_faqs"] += 1
                if faq_rows:
                    faq_stmt = pg_insert(FAQEntry).values(faq_rows).on_conflict_do_nothing(
                        index_elements=["id"]
                    )
                    await tgt_db.execute(faq_stmt)
                    await tgt_db.commit()

                final_docs = int((await tgt_db.execute(select(func.count(Document.id)))).scalar() or 0)
                final_chunks = int((await tgt_db.execute(select(func.count(DocumentChunk.id)))).scalar() or 0)
                final_vecs = int(
                    (
                        await tgt_db.execute(
                            select(func.count(DocumentChunk.id)).where(DocumentChunk.embedding.isnot(None))
                        )
                    ).scalar()
                    or 0
                )
                print(
                    f"\nSYNC COMPLETE in {time.monotonic() - t0:.1f}s -> Target Neon now has "
                    f"{final_docs} docs, {final_chunks} chunks ({final_vecs} with 768-dim vectors).",
                    flush=True,
                )
    finally:
        await src_engine.dispose()
        if tgt_engine is not None:
            await tgt_engine.dispose()

    return stats


def main(argv: Optional[List[str]] = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Sync local Docker Postgres docs & vectors to Neon/remote DB.")
    parser.add_argument("--source", default=settings.DATABASE_URL, help="Source DATABASE_URL (defaults to settings.DATABASE_URL)")
    parser.add_argument("--target", default=os.getenv("TARGET_DATABASE_URL", ""), help="Target Neon/remote DATABASE_URL")
    parser.add_argument("--dry-run", action="store_true", help="Inspect local source counts without writing to target")
    parser.add_argument("--no-upgrade-vectors", action="store_true", help="Skip upgrading existing un-vectorized target docs")
    args = parser.parse_args(argv)

    asyncio.run(
        sync_database(
            source_url=args.source,
            target_url=args.target,
            dry_run=args.dry_run,
            upgrade_missing_vectors=not args.no_upgrade_vectors,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
