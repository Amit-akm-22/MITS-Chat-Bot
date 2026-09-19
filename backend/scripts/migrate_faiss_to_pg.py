#!/usr/bin/env python3
"""
Migration Script: FAISS to pgvector

Reads the existing FAISS index and local document metadata,
extracts the chunks, re-embeds them using nomic-embed-text (if necessary),
and inserts them into the new PostgreSQL pgvector store.
"""

import os
import sys
import json
import asyncio
import logging
from pathlib import Path

# Add project root to path so we can import app modules
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from app.config import get_settings
from app.models.database import init_db, async_session, Document
from app.services.pgvector_store import get_pgvector_store
from app.services.embeddings import generate_embeddings_batch

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
settings = get_settings()


async def migrate():
    """Run the migration."""
    logger.info("Initializing PostgreSQL schema...")
    await init_db()

    faiss_dir = Path(settings.FAISS_INDEX_PATH)
    if not faiss_dir.exists():
        logger.error(f"FAISS index directory not found at {faiss_dir}")
        return

    metadata_file = faiss_dir / "docstore.json"
    if not metadata_file.exists():
        logger.error("docstore.json not found. Cannot migrate without text chunks.")
        return

    logger.info(f"Loading metadata from {metadata_file}")
    with open(metadata_file, "r", encoding="utf-8") as f:
        docstore = json.load(f)

    # Note: docstore structure in LangChain FAISS is typically a dict mapping doc ids to Document dicts
    # Format depends on your exact previous implementation.
    # Assuming: {"doc_id": {"page_content": "...", "metadata": {"source": "...", ...}}}
    
    chunks = []
    metadatas = []
    
    for doc_id, data in docstore.items():
        text = data.get("page_content", "")
        if not text:
            continue
            
        meta = data.get("metadata", {})
        chunks.append(text)
        
        # Build new metadata structure
        filename = os.path.basename(meta.get("source", "unknown"))
        metadatas.append({
            "document_id": str(doc_id)[:36],  # Force 36 char UUID length
            "filename": filename,
            "chunk_index": meta.get("chunk_id", 0),
            "category": "migrated",
            "source_url": meta.get("source_url", ""),
        })

    total_chunks = len(chunks)
    logger.info(f"Found {total_chunks} chunks to migrate.")
    
    if total_chunks == 0:
        logger.info("Nothing to migrate.")
        return

    # We need to generate NEW embeddings because nomic-embed-text (768d) 
    # is likely different from the old sentence-transformers model.
    logger.info("Generating new embeddings via Ollama (this may take a while)...")
    
    # Process in batches to avoid overwhelming memory/Ollama
    batch_size = 50
    store = get_pgvector_store()
    
    async with async_session() as db:
        # Clear existing data first?
        # await store.clear(db)
        
        inserted = 0
        for i in range(0, total_chunks, batch_size):
            batch_chunks = chunks[i:i+batch_size]
            batch_meta = metadatas[i:i+batch_size]
            
            logger.info(f"Processing batch {i} to {i+len(batch_chunks)}...")
            embeddings = await generate_embeddings_batch(batch_chunks)
            
            count = await store.add_chunks(db, batch_chunks, embeddings, batch_meta)
            inserted += count
            await db.commit()
            
        logger.info(f"Migration complete! Inserted {inserted} chunks into pgvector.")


if __name__ == "__main__":
    # Ensure Windows asyncio compatibility
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    
    asyncio.run(migrate())
