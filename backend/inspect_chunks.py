import asyncio
from app.models.database import async_session, ChatHistory, DocumentChunk
from sqlalchemy import select, desc
import json

async def main():
    async with async_session() as session:
        # Check total chunks in DB
        res = await session.execute(select(DocumentChunk).limit(5))
        chunks = res.scalars().all()
        print(f"Sample chunks count: {len(chunks)}")
        for ch in chunks:
            print(f"ID: {ch.id} | File: {ch.filename} | Trust: {ch.trust_score} | Text[:50]: {ch.chunk_text[:50]!r}")

        # Check recent chat
        res = await session.execute(select(ChatHistory).order_by(desc(ChatHistory.created_at)).limit(3))
        chats = res.scalars().all()
        for c in chats:
            print(f"\nChat {c.id}: Q='{c.question}'")
            print(f"Citations ({len(c.citations or [])}): {json.dumps(c.citations, indent=2)}")

if __name__ == "__main__":
    asyncio.run(main())
