import asyncio
from app.models.database import async_session, ChatHistory
from app.services.embeddings import generate_embedding
from app.services.pgvector_store import get_pgvector_store
from app.services.reranker import rerank
from app.config import get_settings
from sqlalchemy import select, desc

async def backfill():
    settings = get_settings()
    store = get_pgvector_store()
    
    async with async_session() as session:
        # Get latest 50 chats
        result = await session.execute(
            select(ChatHistory).order_by(desc(ChatHistory.created_at)).limit(50)
        )
        chats = result.scalars().all()
        print(f"Backfilling up to 50 chats...")
        
        updated = 0
        for i, chat in enumerate(chats):
            citations = chat.citations or []
            has_text = any(bool(c.get("chunk_text") or c.get("text")) for c in citations if isinstance(c, dict))
            if has_text:
                continue
                
            q = chat.question.strip()
            if not q:
                continue
                
            try:
                emb = await generate_embedding(q)
                category_filter = chat.intent if chat.intent not in ("general", "greeting", "out_of_scope", None) else None
                results = await store.hybrid_search(
                    db=session,
                    query=q,
                    query_embedding=emb,
                    top_k=settings.RETRIEVAL_TOP_K,
                    category=category_filter
                )
                if results:
                    reranked = rerank(
                        question=q,
                        candidates=results,
                        top_k=settings.RERANK_TOP_K
                    )
                    reconstructed = [
                        {
                            "id": ch.get("id", ""),
                            "chunk_id": ch.get("id", ""),
                            "chunk_index": ch.get("chunk_index", 0),
                            "title": ch.get("filename", "Unknown Document"),
                            "filename": ch.get("filename", "Unknown Document"),
                            "chunk_text": ch.get("text", ""),
                            "category": ch.get("category", ""),
                            "relevance_score": round(ch.get("rerank_score", ch.get("score", 0)), 3),
                            "source_type": ch.get("source_type", "uploaded"),
                            "trust_score": float(ch.get("trust_score", 0.5)),
                        }
                        for ch in reranked
                    ]
                    chat.citations = reconstructed
                    updated += 1
            except Exception as e:
                print(f"Error on chat {chat.id}: {e}")
                
        await session.commit()
        print(f"Backfill complete! Updated {updated} chats.")

if __name__ == "__main__":
    asyncio.run(backfill())
