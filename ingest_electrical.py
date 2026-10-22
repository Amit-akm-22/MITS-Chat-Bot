import asyncio
import logging
import sys

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
logger = logging.getLogger("electrical_ingest")

async def run():
    sys.path.insert(0, "/app")
    from app.models.database import async_session
    from app.services.ingestion_pipeline import ingest_local_documents

    target_dir = "/app/data/documents/Academic/School&Centre/electrical_department"
    logger.info(f"Scanning {target_dir} for new manual files...")
    
    async with async_session() as db:
        result = await ingest_local_documents(db, directory=target_dir)
        
    logger.info(f"DONE. Ingested {result['files_ingested']} new files, generated {result['chunks_indexed']} chunks. (Skipped {result['files_skipped']} duplicates).")

if __name__ == "__main__":
    asyncio.run(run())
