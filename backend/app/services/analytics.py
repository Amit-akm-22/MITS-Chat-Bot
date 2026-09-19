"""
Analytics service for tracking usage metrics.
"""

import logging
from datetime import datetime, timedelta
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import ChatHistory, Document, AnalyticsEvent

logger = logging.getLogger(__name__)


async def get_analytics_overview(db: AsyncSession) -> dict:
    # Total chats
    result = await db.execute(select(func.count(ChatHistory.id)))
    total_chats = result.scalar() or 0

    # Total documents
    result = await db.execute(select(func.count(Document.id)))
    total_documents = result.scalar() or 0

    # Average response time
    result = await db.execute(select(func.avg(ChatHistory.response_time_ms)))
    avg_response_time = round(result.scalar() or 0, 1)

    # Helpful percentage
    result = await db.execute(
        select(func.count(ChatHistory.id)).where(ChatHistory.was_helpful == True)
    )
    helpful_count = result.scalar() or 0
    helpful_pct = round((helpful_count / max(total_chats, 1)) * 100, 1)

    # Daily chat counts (last 30 days)
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    result = await db.execute(
        select(
            func.date(ChatHistory.created_at).label("date"),
            func.count(ChatHistory.id).label("count"),
        )
        .where(ChatHistory.created_at >= thirty_days_ago)
        .group_by(func.date(ChatHistory.created_at))
        .order_by(func.date(ChatHistory.created_at))
    )
    daily_counts = [{"date": str(row.date), "count": row.count} for row in result.all()]

    return {
        "total_chats": total_chats,
        "total_documents": total_documents,
        "avg_response_time_ms": avg_response_time,
        "top_categories": [],
        "daily_chat_counts": daily_counts,
        "helpful_percentage": helpful_pct,
    }


async def log_analytics_event(db: AsyncSession, event_type: str, event_data: dict = None, session_id: str = None):
    event = AnalyticsEvent(
        event_type=event_type,
        event_data=event_data,
        session_id=session_id,
    )
    db.add(event)
    await db.flush()
