import asyncio
import logging
from sqlalchemy import text
from app.models.database import async_session
from app.services.ingestion_pipeline import seed_golden_knowledge_from_files

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("reseed")

async def reseed():
    async with async_session() as db:
        logger.info("Cleaning old golden knowledge chunks...")
        await db.execute(text("DELETE FROM document_chunks WHERE source_type = 'golden_knowledge';"))
        await db.execute(text("DELETE FROM documents WHERE source_url IN ('seed_faqs_csv', 'golden_knowledge_md');"))
        await db.commit()
        
        logger.info("Reseeding updated golden_knowledge.md...")
        count = await seed_golden_knowledge_from_files(db, project_root="/app", force=True)
        logger.info(f"Successfully reseeded {count} golden knowledge chunks!")

if __name__ == "__main__":
    asyncio.run(reseed())
