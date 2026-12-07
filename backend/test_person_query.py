import asyncio
from app.models.database import async_session
from app.services.graph import classify_node, rewrite_node, retrieve_node, rerank_node
from app.services.nlp_preprocessor import preprocess_query

async def test():
    q = "nishant jain"
    print("Raw query:", q)
    nlp_res = preprocess_query(q)
    print("NLP preprocessed:", nlp_res)
    state = {"question": nlp_res.get("cleaned_query", q), "raw_question": q, "session_id": "test-session"}
    state = await classify_node(state)
    print("Intent:", state.get("intent"))
    state = await rewrite_node(state)
    print("Rewritten query:", state.get("rewritten_query"))
    async with async_session() as db:
        state = await retrieve_node(state, db)
        chunks = state.get("context_chunks", [])
        print("Retrieved chunks count:", len(chunks))
        for i, c in enumerate(chunks[:10]):
            fn = c.get("filename")
            score = c.get("score")
            text = c.get("text", "")[:120].replace("\n", " ")
            print(f"-- Chunk {i}: doc={fn} score={score} text={text}")
        state = await rerank_node(state)
        reranked = state.get("context_chunks", [])
        print("\nAfter reranking:")
        for i, c in enumerate(reranked[:10]):
            fn = c.get("filename")
            rs = c.get("rerank_score")
            raw = c.get("raw_rerank_score")
            norm = c.get("normalized_score")
            text = c.get("text", "")[:120].replace("\n", " ")
            print(f"-- Reranked {i}: doc={fn} rerank_score={rs} raw={raw} norm={norm} text={text}")

if __name__ == "__main__":
    asyncio.run(test())
