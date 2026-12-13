"""
Redis Session Memory — compressed, fact-based conversation memory.

Stores extracted facts (branch, year, name) instead of raw chat history.
Much more efficient than ConversationBufferMemory:
- 20 tokens vs 500 for typical context
- Enables context-aware answers across turns
- Auto-expires after 1 hour
"""

import json
import logging
import re
from typing import Dict, List, Optional
import redis.asyncio as redis

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_redis_client: Optional[redis.Redis] = None


async def _get_redis() -> Optional[redis.Redis]:
    """Get or create Redis connection. Retries on each call if previously unavailable."""
    global _redis_client
    if _redis_client is not None:
        # Verify the existing connection is still alive
        try:
            await _redis_client.ping()
            return _redis_client
        except Exception:
            _redis_client = None  # Reset so we reconnect below

    try:
        client = redis.from_url(settings.REDIS_URL, decode_responses=True)
        await client.ping()
        _redis_client = client
    except Exception as e:
        logger.warning(f"Redis unavailable for memory: {e}")
        _redis_client = None
    return _redis_client


def _memory_key(session_id: str) -> str:
    return f"mits:memory:{session_id}"


async def get_session_context(session_id: str) -> Dict:
    """
    Retrieve compressed session context.

    Returns:
        {
            "facts": {"branch": "iot_ai", "year": "3rd", ...},
            "history": [{"q": "...", "a": "..."}, ...],  # last 5 turns
        }
    """
    client = await _get_redis()
    if not client:
        return {"facts": {}, "history": []}

    try:
        data = await client.get(_memory_key(session_id))
        return json.loads(data) if data else {"facts": {}, "history": []}
    except Exception as e:
        logger.warning(f"Memory read error: {e}")
        return {"facts": {}, "history": []}


def extract_student_facts(text: str) -> Dict[str, str]:
    """Extract programme, branch, and year from user text using 0-latency regex."""
    q = (text or "").lower()
    facts: Dict[str, str] = {}

    prog_patterns = [
        (r"\bb\.?\s?tech\b", "B.Tech"),
        (r"\bm\.?\s?tech\b", "M.Tech"),
        (r"\bmba\b", "MBA"),
        (r"\bmca\b", "MCA"),
        (r"\bph\.?\s?d\b", "Ph.D"),
        (r"\bb\.?\s?arch\b", "B.Arch"),
    ]
    for pat, label in prog_patterns:
        if re.search(pat, q):
            facts["programme"] = label
            break

    branch_patterns = [
        (r"\bcse\b|computer science(?:\s+and\s+engineering)?", "CSE"),
        (r"\bcsd\b|computer science(?:\s+and\s+)?design", "CSD"),
        (r"\biot\b|internet of things", "IoT"),
        (r"\bmac\b|mathematics and computing", "MAC"),
        (r"\bece\b|electronics(?:\s+and\s+)?communication", "ECE"),
        (r"\beee\b|\bee\b|electrical engineering", "EE"),
        (r"\bme\b|mechanical engineering", "ME"),
        (r"\bce\b|civil engineering", "CE"),
        (r"\bit\b|information technology", "IT"),
        (r"\bbiotech\b|biotechnology", "Biotech"),
    ]
    for pat, label in branch_patterns:
        if re.search(pat, q):
            facts["branch"] = label
            break

    year_match = re.search(r"\b(1st|2nd|3rd|4th|first|second|third|fourth)\s+year\b", q)
    if year_match:
        facts["year"] = year_match.group(1)

    return facts


async def save_turn(
    session_id: str,
    question: str,
    answer: str,
    extracted_facts: Optional[Dict] = None,
):
    """
    Save a conversation turn with compressed facts.

    Args:
        session_id: Session identifier
        question: User's question
        answer: Bot's answer (truncated to 200 chars for storage)
        extracted_facts: e.g. {"branch": "cse", "year": "2nd"}
    """
    client = await _get_redis()
    if not client:
        return

    try:
        ctx = await get_session_context(session_id)

        # Append turn (keep last 5 only)
        ctx["history"].append({
            "q": question[:200],
            "a": answer[:200],
        })
        ctx["history"] = ctx["history"][-5:]

        # Auto-extract facts if caller didn't pass them explicitly
        if extracted_facts is None:
            extracted_facts = extract_student_facts(question)

        # Merge new facts (overwrite existing keys)
        if extracted_facts:
            ctx["facts"].update(extracted_facts)

        await client.setex(
            _memory_key(session_id),
            settings.SESSION_MEMORY_TTL,
            json.dumps(ctx, ensure_ascii=False),
        )
    except Exception as e:
        logger.warning(f"Memory write error: {e}")


async def clear_session(session_id: str):
    """Clear memory for a session."""
    client = await _get_redis()
    if client:
        await client.delete(_memory_key(session_id))


def format_memory_for_prompt(context: Dict) -> str:
    """
    Format session memory into a prompt-friendly string.

    Example output:
        Student Info: branch=IoT & AI, year=3rd
        Recent: Q: Am I eligible for placement? A: As a 3rd year student...
    """
    parts = []

    if context.get("facts"):
        facts_str = ", ".join(f"{k}={v}" for k, v in context["facts"].items())
        parts.append(f"Student Info: {facts_str}")

    if context.get("history"):
        recent = context["history"][-2:]  # Last 2 turns for prompt
        for turn in recent:
            parts.append(f"Previous Q: {turn['q']}")
            parts.append(f"Previous A: {turn['a']}")

    return "\n".join(parts) if parts else ""
