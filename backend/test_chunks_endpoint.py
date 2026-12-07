import asyncio
import httpx
from app.core.security import create_access_token
from app.config import get_settings
from app.models.database import async_session, ChatHistory
from sqlalchemy import select, desc

async def test():
    settings = get_settings()
    token = create_access_token({"sub": settings.ADMIN_USERNAME})
    
    async with async_session() as session:
        res = await session.execute(select(ChatHistory).order_by(desc(ChatHistory.created_at)).limit(1))
        chat = res.scalar_one_or_none()
        if not chat:
            print("No chats found")
            return
        chat_id = chat.id
        print(f"Testing for chat {chat_id}: Q='{chat.question}'")

    async with httpx.AsyncClient() as client:
        url = f"http://localhost:8100/api/admin/chats/{chat_id}/chunks"
        headers = {"Authorization": f"Bearer {token}"}
        resp = await client.get(url, headers=headers)
        print("Status:", resp.status_code)
        if resp.status_code == 200:
            data = resp.json()
            print(f"Got {data['chunks_count']} chunks:")
            for i, ch in enumerate(data['chunks']):
                fn = ch.get('filename') or ch.get('title')
                score = ch.get('relevance_score')
                text_preview = (ch.get('chunk_text') or ch.get('text') or '')[:70].replace('\n', ' ')
                print(f"  [{i+1}] {fn} (score: {score}): {text_preview}")
        else:
            print("Error body:", resp.text)

if __name__ == "__main__":
    asyncio.run(test())
