import sys
import os
import asyncio

sys.path.append("/app")
from app.services.ingestion_pipeline import ingest_local_documents
from app.db.database import SessionLocal

async def run():
    print("Scanning /app/data/documents/Administration for new manual files...")
    db = SessionLocal()
    try:
        await ingest_local_documents(db, directory="/app/data/documents/Administration")
    finally:
        db.close()

if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run())
    print("DONE.")
