"""
Full ingestion orchestrator — bootstrap the MITS chatbot knowledge base end to end.

Idempotent by design: safe to re-run. Runs, in order:
  1. Schema init (create tables + extensions)
  2. Golden knowledge      — seed from mits_faqs.csv + data/golden_knowledge.md (if empty)
  3. FAQ short-circuit      — populate faq_entries from mits_faqs.csv (dedup by question)
  4. Local documents        — sweep data/documents/ (dedup by content hash)      [closes G9]
  5. Web crawl              — crawl the MITS site                    (--crawl)
  6. Crawled PDFs           — download + ingest PDFs found in the crawl (--crawl-pdfs) [closes G1]
  7. Knowledge graph        — extract entities/edges for every document (unless --skip-graph)
  8. Maintenance            — dedup / cleanup / embeddings
  9. Verification           — print row counts per table

Usage (from the backend/ directory, project venv active):
    python -m scripts.full_ingest                          # local lanes + graph (no network crawl)
    python -m scripts.full_ingest --crawl --crawl-pdfs     # everything, including crawl + crawled PDFs
    python -m scripts.full_ingest --crawl --max-pages 100  # bounded crawl
    python -m scripts.full_ingest --skip-graph             # skip the (slow, LLM-heavy) graph build
    python -m scripts.full_ingest --delete-orphans         # aggressive maintenance

Preconditions: PostgreSQL+pgvector and Ollama (nomic-embed-text; qwen2.5:7b for --graph) reachable.
"""

import argparse
import asyncio
import csv
import logging
from pathlib import Path

from sqlalchemy import select, func

from app.models.database import (
    async_session, init_db,
    Document, DocumentChunk, Entity, Relationship, FAQEntry, SemanticCache,
)
from app.services.ingestion_pipeline import (
    seed_golden_knowledge_from_files, ingest_local_documents,
    crawl_and_ingest, ingest_pdf_urls,
)
from app.services.graph_extractor import extract_and_store_for_document
from app.services.graph_maintenance import run_nightly_maintenance

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("full_ingest")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
FAQS_CSV = PROJECT_ROOT / "mits_faqs.csv"
GOLDEN_MD = PROJECT_ROOT / "data" / "golden_knowledge.md"


def _banner(title: str):
    logger.info("=" * 60)
    logger.info(title)
    logger.info("=" * 60)


# ── Phase 3: FAQ short-circuit table ─────────────────────

async def seed_faq_entries(db) -> int:
    """Populate faq_entries from mits_faqs.csv, deduped by question text."""
    if not FAQS_CSV.exists():
        logger.warning(f"FAQ CSV not found: {FAQS_CSV}")
        return 0

    existing_q = {
        row[0] for row in (await db.execute(select(FAQEntry.question))).all()
    }
    inserted = 0
    with open(FAQS_CSV, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            q = (row.get("question") or "").strip().strip('"')
            a = (row.get("answer") or "").strip().strip('"')
            cat = (row.get("category") or "").strip() or None
            if not q or not a or q in existing_q:
                continue
            try:
                prio = int(row.get("priority") or 0)
            except ValueError:
                prio = 0
            db.add(FAQEntry(question=q, answer=a, category=cat, priority=prio))
            existing_q.add(q)
            inserted += 1
    if inserted:
        await db.commit()
    logger.info(f"faq_entries: {inserted} new rows inserted.")
    return inserted


# ── Phase 7: Knowledge graph ─────────────────────────────

async def build_graph(db) -> dict:
    doc_ids = [r[0] for r in (await db.execute(select(Document.id))).all()]
    totals = {"chunks": 0, "entities": 0, "relationships": 0}
    for i, did in enumerate(doc_ids, 1):
        try:
            res = await extract_and_store_for_document(db, did, force=False)
            for k in totals:
                totals[k] += res.get(k, 0)
        except Exception as e:
            logger.error(f"[{i}/{len(doc_ids)}] graph extract failed for {did}: {e}")
    logger.info(f"Graph build: {totals} (over {len(doc_ids)} documents).")
    return totals


# ── Phase 9: Verification ────────────────────────────────

async def verify(db):
    async def count(model):
        return (await db.execute(select(func.count(model.id)))).scalar() or 0

    by_source = await db.execute(
        select(DocumentChunk.source_type, func.count(DocumentChunk.id))
        .group_by(DocumentChunk.source_type)
    )
    null_emb = (await db.execute(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.embedding.is_(None))
    )).scalar() or 0

    _banner("VERIFICATION")
    logger.info(f"documents          : {await count(Document)}")
    logger.info(f"document_chunks     : {await count(DocumentChunk)}")
    for src, n in by_source.all():
        logger.info(f"    └─ {src or 'unknown':<18}: {n}")
    logger.info(f"    └─ chunks w/ NULL embedding (failed embeds): {null_emb}")
    logger.info(f"faq_entries         : {await count(FAQEntry)}")
    logger.info(f"kg_entities         : {await count(Entity)}")
    logger.info(f"kg_relationships    : {await count(Relationship)}")
    logger.info(f"semantic_cache      : {await count(SemanticCache)}")


# ── Orchestrator ─────────────────────────────────────────

async def run(args):
    _banner("Phase 1 — Schema init")
    await init_db()

    async with async_session() as db:
        _banner("Phase 2 — Golden knowledge")
        await seed_golden_knowledge_from_files(db)

        _banner("Phase 3 — FAQ short-circuit table")
        await seed_faq_entries(db)

        _banner("Phase 4 — Local documents sweep (data/documents/)")
        logger.info(await ingest_local_documents(db))

        if args.crawl:
            _banner("Phase 5 — Web crawl")
            crawl_result = await crawl_and_ingest(db, max_pages=args.max_pages)
            logger.info({k: v for k, v in crawl_result.items() if k != "pdf_urls"})

            if args.crawl_pdfs and crawl_result.get("pdf_urls"):
                _banner("Phase 6 — Crawled PDF ingestion")
                logger.info(await ingest_pdf_urls(
                    db, crawl_result["pdf_urls"], max_pdfs=args.max_pdfs
                ))
        else:
            logger.info("Phase 5/6 — web crawl skipped (pass --crawl to enable).")

        if not args.skip_graph:
            _banner("Phase 7 — Knowledge graph")
            await build_graph(db)
        else:
            logger.info("Phase 7 — graph build skipped (--skip-graph).")

        _banner("Phase 8 — Maintenance")
        report = await run_nightly_maintenance(
            db, delete_orphan_singletons=args.delete_orphans
        )
        logger.info(report)

        await verify(db)

    _banner("FULL INGESTION COMPLETE")


def main():
    p = argparse.ArgumentParser(description="MITS full ingestion orchestrator")
    p.add_argument("--crawl", action="store_true", help="Enable the web crawl (network)")
    p.add_argument("--crawl-pdfs", action="store_true",
                   help="Download + ingest PDFs discovered during the crawl")
    p.add_argument("--max-pages", type=int, default=None, help="Cap crawled pages")
    p.add_argument("--max-pdfs", type=int, default=None, help="Cap crawled PDFs ingested")
    p.add_argument("--skip-graph", action="store_true", help="Skip the graph build")
    p.add_argument("--delete-orphans", action="store_true",
                   help="Delete single-mention orphan entities during maintenance")
    args = p.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
