import asyncio
from app.models.database import async_session, ChatHistory, DocumentChunk
from app.services.embeddings import generate_embedding
from app.services.pgvector_store import get_pgvector_store
from app.services.reranker import rerank
from sqlalchemy import select, desc
import json

async def test():
    store = get_pgvector_store()
    async with async_session() as session:
        # Check recent 3 chats
        res = await session.execute(select(ChatHistory).order_by(desc(ChatHistory.created_at)).limit(3))
        chats = res.scalars().all()
        for chat in chats:
            q = chat.question
            print(f"Retrieving for Q: '{q}'...")
            emb = await generate_embedding(q)
            results = await store.hybrid_search(session, q, emb, top_k=20)
            reranked = rerank(q, results, top_k=8)
            print(f"  Got {len(reranked)} chunks:")
            for i, ch in enumerate(reranked):
                print(f"    [{i+1}] {ch.get('filename')} (score: {ch.get('rerank_score')}) text[:60]: {ch.get('text', '')[:60]!r}")

if __name__ == "__main__":
    asyncio.run(test())
