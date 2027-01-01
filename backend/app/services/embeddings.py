"""
Ollama Embedding Service — nomic-embed-text via Ollama API with fast cloud circuit-breaker.

When deployed without an Ollama server (e.g. Render + Vercel cloud setup), repeated
connection timeouts are avoided via a 60s unreachable cooldown so callers can fall back
immediately to keyword/metadata/person hybrid retrieval and Cross-Encoder reranking.
"""

import asyncio
import logging
import time
from typing import List, Optional

import httpx
import numpy as np

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_OLLAMA_COOLDOWN_SECONDS = 60.0
_ollama_down_until: float = 0.0


def _ollama_in_cooldown() -> bool:
    return time.monotonic() < _ollama_down_until


def _mark_ollama_down(reason: Exception) -> None:
    global _ollama_down_until
    if not _ollama_in_cooldown():
        logger.warning(
            f"Ollama unreachable at {settings.OLLAMA_BASE_URL} ({reason}); "
            f"skipping vector embeddings for {int(_OLLAMA_COOLDOWN_SECONDS)}s (keyword/rerank fallback active)"
        )
    _ollama_down_until = time.monotonic() + _OLLAMA_COOLDOWN_SECONDS


async def generate_embedding(text: str) -> List[float]:
    """Generate a single embedding via Ollama nomic-embed-text."""
    if _ollama_in_cooldown():
        raise ConnectionError("Ollama embedding service in cooldown (unreachable)")

    timeout = httpx.Timeout(20.0, connect=2.5)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/embeddings",
                json={"model": settings.EMBEDDING_MODEL, "prompt": text},
            )
            response.raise_for_status()
            return response.json()["embedding"]
    except (httpx.ConnectError, httpx.ConnectTimeout, OSError) as e:
        _mark_ollama_down(e)
        raise
    except Exception as e:
        logger.error(f"Embedding generation failed: {e}")
        raise


async def generate_embeddings_batch(texts: List[str], retries: int = 2) -> np.ndarray:
    """
    Generate embeddings for a batch of texts.
    Fails fast when Ollama is unreachable (so cloud keyword/rerank fallbacks engage cleanly).
    """
    if _ollama_in_cooldown():
        raise ConnectionError("Ollama embedding service in cooldown (unreachable)")

    embeddings = []
    for i, text in enumerate(texts):
        last_err: Optional[Exception] = None
        for attempt in range(retries + 1):
            try:
                emb = await generate_embedding(text)
                if not emb or len(emb) != settings.EMBEDDING_DIMENSION:
                    raise ValueError(f"Invalid embedding dimension: {len(emb) if emb else 0}")
                embeddings.append(emb)
                last_err = None
                break
            except (httpx.ConnectError, httpx.ConnectTimeout, ConnectionError, OSError) as ce:
                # Never retry 3x per chunk when Ollama host itself isn't reachable
                raise RuntimeError(f"Ollama unreachable at chunk {i}: {ce}") from ce
            except Exception as e:
                last_err = e
                if attempt < retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
        if last_err is not None:
            logger.error(f"Failed to embed chunk {i} after {retries + 1} attempts: {last_err}")
            raise RuntimeError(f"Embedding generation failed at chunk {i}: {last_err}") from last_err

    return np.array(embeddings, dtype=np.float32)


async def check_embedding_model() -> bool:
    """Verify nomic-embed-text is available in Ollama."""
    if _ollama_in_cooldown():
        return False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(4.0, connect=2.0)) as client:
            response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
            if response.status_code == 200:
                models = [m["name"] for m in response.json().get("models", [])]
                return any(settings.EMBEDDING_MODEL in m for m in models)
    except Exception:
        pass
    return False
