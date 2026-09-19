"""
Rate limiting middleware using in-memory sliding window.
Falls back gracefully — no Redis dependency for basic rate limiting.
"""

import time
from collections import defaultdict
from typing import Dict, List
from fastapi import Request, HTTPException

from app.config import get_settings

settings = get_settings()

# In-memory store: {ip: [(timestamp, ...)]}
_request_log: Dict[str, List[float]] = defaultdict(list)

# In-memory store for bans: {ip: ban_expiration_timestamp}
_banned_ips: Dict[str, float] = {}


async def rate_limit_middleware(request: Request):
    """Check rate limit before processing request. Applies 1-hour ban on violation."""
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    
    # Check if currently banned
    if client_ip in _banned_ips:
        if now < _banned_ips[client_ip]:
            time_left = int(_banned_ips[client_ip] - now)
            minutes = time_left // 60
            raise HTTPException(
                status_code=429,
                detail=f"You have been rate-limited due to spamming. Please try again in {minutes} minutes.",
            )
        else:
            del _banned_ips[client_ip]

    window = settings.RATE_LIMIT_WINDOW

    # Clean old entries
    _request_log[client_ip] = [
        ts for ts in _request_log[client_ip] if now - ts < window
    ]

    if len(_request_log[client_ip]) >= settings.RATE_LIMIT_REQUESTS:
        # Ban for 1 hour (3600 seconds)
        _banned_ips[client_ip] = now + 3600
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. You have been banned for 1 hour to prevent abuse.",
        )

    _request_log[client_ip].append(now)
