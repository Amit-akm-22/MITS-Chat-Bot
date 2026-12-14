"""
Rate limiting middleware using Redis sliding window (shared across workers)
with graceful in-memory fallback, respecting reverse-proxy IP headers.
"""

import time
from collections import defaultdict
from typing import Dict, List
from fastapi import Request, HTTPException

from app.config import get_settings

settings = get_settings()

# In-memory fallback stores when Redis is unavailable
_request_log: Dict[str, List[float]] = defaultdict(list)
_banned_ips: Dict[str, float] = {}


def _get_client_ip(request: Request) -> str:
    """Extract real client IP behind Nginx/reverse proxy."""
    x_real_ip = request.headers.get("X-Real-IP")
    if x_real_ip:
        return x_real_ip.strip()
    x_forwarded_for = request.headers.get("X-Forwarded-For")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def rate_limit_middleware(request: Request):
    """Check rate limit before processing request. Applies 1-hour ban on violation."""
    client_ip = _get_client_ip(request)
    window = settings.RATE_LIMIT_WINDOW
    limit = settings.RATE_LIMIT_REQUESTS

    # Try Redis first so rate limits are shared across all Uvicorn workers
    try:
        from app.services.cache_service import get_redis
        r = await get_redis()
        if r is not None:
            ban_key = f"mits:rl:ban:{client_ip}"
            ttl = await r.ttl(ban_key)
            if ttl and ttl > 0:
                raise HTTPException(
                    status_code=429,
                    detail=f"You have been rate-limited due to spamming. Please try again in {ttl // 60} minutes.",
                )
            req_key = f"mits:rl:req:{client_ip}"
            count = await r.incr(req_key)
            if count == 1:
                await r.expire(req_key, window)
            if count > limit:
                await r.setex(ban_key, 3600, "1")
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded. You have been banned for 1 hour to prevent abuse.",
                )
            return
    except HTTPException:
        raise
    except Exception:
        pass  # Fall back to in-memory limiter if Redis is unreachable

    now = time.time()
    if client_ip in _banned_ips:
        if now < _banned_ips[client_ip]:
            minutes = int(_banned_ips[client_ip] - now) // 60
            raise HTTPException(
                status_code=429,
                detail=f"You have been rate-limited due to spamming. Please try again in {minutes} minutes.",
            )
        del _banned_ips[client_ip]

    _request_log[client_ip] = [ts for ts in _request_log[client_ip] if now - ts < window]
    if len(_request_log[client_ip]) >= limit:
        _banned_ips[client_ip] = now + 3600
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. You have been banned for 1 hour to prevent abuse.",
        )
    _request_log[client_ip].append(now)
