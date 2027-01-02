"""
Sync local Docker PostgreSQL knowledge base (documents, 768-dim pgvector chunks, FAQs)
into a target remote PostgreSQL/Neon database idempotently.

Usage (inside running mits-backend Docker container):
    python -m app.services.sync_to_neon --target "postgresql://neondb_owner:...@.../neondb?sslmode=require"
    python -m app.services.sync_to_neon --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select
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


async def sync_database(
    source_url: str,
    target_url: Optional[str],
    dry_run: bool = False,
    upgrade_missing_vectors: bool = True,
) -> Dict[str, Any]:
    """Copy documents, vectorized chunks, and FAQs from source_url to target_url."""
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

            faqs_res = await src_db.execute(select(FAQEntry))
            source_faqs = list(faqs_res.scalars().all())

            if dry_run:
                total_chunks = int(
                    (await src_db.execute(select(func.count(DocumentChunk.id)))).scalar() or 0
                )
                vec_chunks = int(
                    (
                        await src_db.execute(
                            select(func.count(DocumentChunk.id)).where(DocumentChunk.embedding.isnot(None))
                        )
                    ).scalar()
                    or 0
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
                # Index existing target documents to prevent duplicates
                existing_res = await tgt_db.execute(select(Document))
                existing_docs = list(existing_res.scalars().all())
                by_id = {d.id: d for d in existing_docs}
                by_src = {(d.filename, d.source_url or ""): d for d in existing_docs}
                by_hash = {
                    (d.metadata_json or {}).get("content_hash"): d
                    for d in existing_docs
                    if isinstance(d.metadata_json, dict) and (d.metadata_json or {}).get("content_hash")
                }

                for idx, sdoc in enumerate(source_docs, start=1):
                    chunks_res = await src_db.execute(
                        select(DocumentChunk)
                        .where(DocumentChunk.document_id == sdoc.id)
                        .order_by(DocumentChunk.chunk_index.asc())
                    )
                    src_chunks = list(chunks_res.scalars().all())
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
                    )

                    if match is not None:
                        if not upgrade_missing_vectors:
                            stats["skipped_docs"] += 1
                            continue
                        null_vec_count = int(
                            (
                                await tgt_db.execute(
                                    select(func.count(DocumentChunk.id)).where(
                                        DocumentChunk.document_id == match.id,
                                        DocumentChunk.embedding.is_(None),
                                    )
                                )
                            ).scalar()
                            or 0
                        )
                        if null_vec_count == 0:
                            stats["skipped_docs"] += 1
                            continue

                        # Upgrade existing un-vectorized doc chunks in target with local 768-dim vectors
                        await tgt_db.execute(
                            delete(DocumentChunk).where(DocumentChunk.document_id == match.id)
                        )
                        for ch in src_chunks:
                            tgt_db.add(
                                DocumentChunk(
                                    document_id=match.id,
                                    chunk_text=ch.chunk_text,
                                    chunk_index=ch.chunk_index,
                                    category=ch.category,
                                    source_url=ch.source_url,
                                    filename=ch.filename,
                                    embedding=list(ch.embedding) if ch.embedding is not None else None,
                                    trust_score=ch.trust_score,
                                    source_type=ch.source_type,
                                    rl_reward=ch.rl_reward,
                                    rl_positive_count=ch.rl_positive_count,
                                    rl_negative_count=ch.rl_negative_count,
                                )
                            )
                        match.chunk_count = len(src_chunks)
                        await tgt_db.commit()
                        stats["upgraded_docs"] += 1
                        stats["synced_chunks"] += len(src_chunks)
                        print(f"[{idx}/{len(source_docs)}] Upgraded vectors: {sdoc.filename[:60]} ({len(src_chunks)} chunks)")
                        continue

                    new_doc = Document(
                        id=sdoc.id,
                        filename=sdoc.filename,
                        file_type=sdoc.file_type,
                        file_size=sdoc.file_size,
                        chunk_count=len(src_chunks),
                        category=sdoc.category,
                        source_url=sdoc.source_url,
                        status=sdoc.status or "indexed",
                        metadata_json=sdoc.metadata_json,
                        uploaded_at=sdoc.uploaded_at,
                        indexed_at=sdoc.indexed_at,
                    )
                    tgt_db.add(new_doc)
                    for ch in src_chunks:
                        tgt_db.add(
                            DocumentChunk(
                                id=ch.id,
                                document_id=new_doc.id,
                                chunk_text=ch.chunk_text,
                                chunk_index=ch.chunk_index,
                                category=ch.category,
                                source_url=ch.source_url,
                                filename=ch.filename,
                                embedding=list(ch.embedding) if ch.embedding is not None else None,
                                trust_score=ch.trust_score,
                                source_type=ch.source_type,
                                rl_reward=ch.rl_reward,
                                rl_positive_count=ch.rl_positive_count,
                                rl_negative_count=ch.rl_negative_count,
                            )
                        )
                    await tgt_db.commit()
                    by_id[new_doc.id] = new_doc
                    by_src[(new_doc.filename, new_doc.source_url or "")] = new_doc
                    if s_hash:
                        by_hash[s_hash] = new_doc
                    stats["inserted_docs"] += 1
                    stats["synced_chunks"] += len(src_chunks)
                    print(f"[{idx}/{len(source_docs)}] Synced: {sdoc.filename[:60]} ({len(src_chunks)} chunks)")

                # Sync curated FAQ entries cleanly (dedup by question text)
                existing_q = {
                    row[0] for row in (await tgt_db.execute(select(FAQEntry.question))).all()
                }
                for faq in source_faqs:
                    if faq.question not in existing_q:
                        tgt_db.add(
                            FAQEntry(
                                id=faq.id,
                                question=faq.question,
                                answer=faq.answer,
                                category=faq.category,
                                priority=faq.priority,
                                is_active=faq.is_active,
                            )
                        )
                        existing_q.add(faq.question)
                        stats["synced_faqs"] += 1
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
                    f"\nSYNC COMPLETE -> Target Neon now has {final_docs} docs, "
                    f"{final_chunks} chunks ({final_vecs} with 768-dim vectors)."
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
