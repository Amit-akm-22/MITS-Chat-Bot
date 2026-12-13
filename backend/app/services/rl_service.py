"""
Reinforcement Learning (Closed-Loop Feedback) Service.

Implements:
1. Scalar reward computation from user rating, was_solved, and feedback category.
2. Bounded Exponential Moving Average (EMA) bandit updates on document_chunks.rl_reward.
"""

import logging
from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import DocumentChunk, RLEvent

logger = logging.getLogger(__name__)

RL_ALPHA = 0.15
RL_MIN = 0.75
RL_MAX = 1.35


def compute_reward(
    rating: int,
    was_solved: Optional[bool] = None,
    category: Optional[str] = None,
) -> float:
    """Map 1-5 rating + flags to a bounded scalar reward in [-1.0, +1.0]."""
    if rating >= 5:
        r = 1.0
    elif rating == 4:
        r = 0.5
    elif rating == 3:
        r = 0.0
    elif rating == 2:
        r = -0.5
    else:
        r = -1.0

    if was_solved is True and r > 0:
        r = min(1.0, r + 0.1)
    elif was_solved is False and r < 0:
        r = max(-1.0, r - 0.1)

    if category == "wrong_info" and r < 0:
        r = max(-1.0, r * 1.25)

    return round(r, 4)


async def apply_chunk_feedback(
    db: AsyncSession,
    chunk_ids: List[str],
    reward_delta: float,
    is_new_vote: bool = True,
    new_reward: float = 0.0,
) -> int:
    """
    Update rl_reward on cited document_chunks using bounded EMA.
    Uses reward_delta so updating an existing feedback row cannot spam-inflate scores.
    """
    clean_ids = [cid for cid in chunk_ids if cid]
    if not clean_ids or (reward_delta == 0.0 and not is_new_vote):
        return 0

    result = await db.execute(
        select(DocumentChunk).where(DocumentChunk.id.in_(clean_ids))
    )
    chunks = result.scalars().all()
    updated = 0
    for chunk in chunks:
        old_val = float(getattr(chunk, "rl_reward", 1.0) or 1.0)
        target = 1.0 + 0.35 * reward_delta
        new_val = (1.0 - RL_ALPHA) * old_val + RL_ALPHA * target
        chunk.rl_reward = round(max(RL_MIN, min(RL_MAX, new_val)), 4)

        if is_new_vote:
            if new_reward > 0:
                chunk.rl_positive_count = int(getattr(chunk, "rl_positive_count", 0) or 0) + 1
            elif new_reward < 0:
                chunk.rl_negative_count = int(getattr(chunk, "rl_negative_count", 0) or 0) + 1
        updated += 1

    if updated:
        logger.info(f"RL chunk update: {updated} chunks | delta={reward_delta:+.2f}")
    return updated


async def record_rl_event(
    db: AsyncSession,
    *,
    chat_id: str,
    session_id: str,
    user_identifier: str,
    intent: Optional[str],
    rating: int,
    reward: float,
    reward_delta: float,
    chunks_affected: int,
    cache_evicted: bool,
    feedback_text: Optional[str] = None,
) -> None:
    """Persist an immutable RL audit event for admin visibility."""
    event = RLEvent(
        chat_id=chat_id,
        session_id=session_id,
        user_identifier=user_identifier or "anonymous",
        intent=intent,
        rating=rating,
        reward=reward,
        reward_delta=reward_delta,
        chunks_affected=chunks_affected,
        cache_evicted=cache_evicted,
        feedback_text=(feedback_text or "")[:1000] or None,
    )
    db.add(event)
