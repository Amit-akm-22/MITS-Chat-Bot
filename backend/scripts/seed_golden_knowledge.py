"""
Seed Golden Knowledge Base — MITS AI Chatbot.

Ingests curated, verified knowledge (mits_faqs.csv + data/golden_knowledge.md)
into the pgvector store with trust_score=1.0 so it ranks above all web-crawled
content.

Run once after database initialization:
    python scripts/seed_golden_knowledge.py           # idempotent (skips if already seeded)
    python scripts/seed_golden_knowledge.py --force    # seed even if golden chunks exist

The actual seeding logic is the single shared implementation in
app.services.ingestion_pipeline.seed_golden_knowledge_from_files — used here, by
app startup, by the admin reseed endpoint, and by scripts/full_ingest.py.
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# Add project root to path so `app` is importable when run as a plain script.
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.models.database import async_session, init_db
from app.services.ingestion_pipeline import seed_golden_knowledge_from_files

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def main(force: bool):
    logger.info("Initializing database...")
    await init_db()

    async with async_session() as db:
        total = await seed_golden_knowledge_from_files(db, force=force)

    if total:
        logger.info(f"✓ Golden knowledge seeding complete: {total} chunks indexed")
    else:
        logger.info("✓ Golden knowledge already present — nothing to seed (use --force to reseed)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed MITS golden knowledge")
    parser.add_argument("--force", action="store_true",
                        help="Seed even if golden chunks already exist (may duplicate)")
    args = parser.parse_args()
    asyncio.run(main(args.force))
