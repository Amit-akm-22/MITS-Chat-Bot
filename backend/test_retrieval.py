import asyncio
from app.models.database import async_session
from app.services.pgvector_store import get_pgvector_store
from app.services.embeddings import generate_embedding
from app.services.llm_service import build_rag_prompt

async def test():
    async with async_session() as db:
        store = get_pgvector_store()
        
        for query in ['admission process', 'vice chancellor', 'about mits college', 'alumni count']:
            emb = await generate_embedding(query)
            res = await store.hybrid_search(db, query, emb, top_k=3)
            print(f"\nQuery: '{query}' -> {len(res)} results")
            for r in res:
                score = r.get('rerank_score', r.get('rrf_score', r.get('score', 0)))
                print(f"  - [{score:.3f}] {r.get('filename','?')[:60]}")
                print(f"    text: {r.get('text','')[:100]}")

asyncio.run(test())

