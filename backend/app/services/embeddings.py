"""
Ollama Embedding Service — nomic-embed-text via Ollama API.

Replaces sentence-transformers with Ollama-served nomic-embed-text (768d).
Benefits: single inference runtime (Ollama), better RAG quality, no Python model loading.
"""

import httpx
import numpy as np
import logging
from typing import List, Optional

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


async def generate_embedding(text: str) -> List[float]:
    """Generate a single embedding via Ollama nomic-embed-text."""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/embeddings",
                json={"model": settings.EMBEDDING_MODEL, "prompt": text},
            )
            response.raise_for_status()
            return response.json()["embedding"]
    except Exception as e:
        logger.error(f"Embedding generation failed: {e}")
        raise


async def generate_embeddings_batch(texts: List[str], retries: int = 2) -> np.ndarray:
    """
    Generate embeddings for a batch of texts.
    Processes sequentially via Ollama (CPU-safe, avoids overload).
    Retries transient failures and raises instead of writing zero-vectors.
    """
    import asyncio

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
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
            if response.status_code == 200:
                models = [m["name"] for m in response.json().get("models", [])]
                return any(settings.EMBEDDING_MODEL in m for m in models)
    except Exception:
        pass
    return False
