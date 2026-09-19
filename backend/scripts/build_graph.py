"""
Backfill the knowledge graph from already-ingested document chunks.

Use this to:
  - Bootstrap the graph over content ingested BEFORE the KG layer existed.
  - Re-process documents after tuning the extraction prompt (--force).
  - Build the graph when no Celery worker is running (extraction enqueue is a no-op
    in that case, so chunks are stored but not yet graphed).

Usage (from the backend/ directory, with the project venv active):
    python -m scripts.build_graph                 # all documents, skip done chunks
    python -m scripts.build_graph --force         # re-extract every chunk
    python -m scripts.build_graph --doc <doc_id>  # one document only
    python -m scripts.build_graph --limit 50      # cap number of documents

Idempotent: chunks with a successful kg_extraction_log row are skipped unless --force.
"""

import argparse
import asyncio
import logging

from sqlalchemy import select, func

from app.models.database import async_session, Document, Entity, Relationship
from app.services.graph_extractor import extract_and_store_for_document

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("build_graph")


async def _run(doc_id: str | None, force: bool, limit: int | None):
    async with async_session() as db:
        if doc_id:
            doc_ids = [doc_id]
        else:
            stmt = select(Document.id).order_by(Document.uploaded_at)
            if limit:
                stmt = stmt.limit(limit)
            doc_ids = [row[0] for row in (await db.execute(stmt)).all()]

        logger.info(f"Building knowledge graph for {len(doc_ids)} document(s) "
                    f"(force={force})")

        totals = {"chunks": 0, "entities": 0, "relationships": 0}
        for i, did in enumerate(doc_ids, 1):
            try:
                result = await extract_and_store_for_document(db, did, force=force)
                for k in totals:
                    totals[k] += result.get(k, 0)
                logger.info(f"[{i}/{len(doc_ids)}] doc={did} → "
                            f"{result['entities']} entities, "
                            f"{result['relationships']} relationships")
            except Exception as e:
                logger.error(f"[{i}/{len(doc_ids)}] doc={did} FAILED: {e}")

        ent_total = (await db.execute(select(func.count(Entity.id)))).scalar() or 0
        rel_total = (await db.execute(select(func.count(Relationship.id)))).scalar() or 0

    logger.info("=" * 50)
    logger.info(f"Backfill complete. New this run: {totals}")
    logger.info(f"Graph now holds {ent_total} entities and {rel_total} relationships.")
    logger.info("=" * 50)


def main():
    parser = argparse.ArgumentParser(description="Backfill the MITS knowledge graph.")
    parser.add_argument("--doc", dest="doc_id", default=None, help="Single document id")
    parser.add_argument("--force", action="store_true", help="Re-extract every chunk")
    parser.add_argument("--limit", type=int, default=None, help="Max documents to process")
    args = parser.parse_args()
    asyncio.run(_run(args.doc_id, args.force, args.limit))


if __name__ == "__main__":
    main()
