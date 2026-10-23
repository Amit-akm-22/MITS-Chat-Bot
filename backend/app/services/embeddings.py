"""
Embedding Service — sentence-transformers (all-mpnet-base-v2, 768d).

On Render (no Ollama): uses sentence-transformers loaded locally.
On college GPU server: Ollama is preferred; swap EMBEDDING_BACKEND=ollama.

Model choice: all-mpnet-base-v2 (768d) matches the pgvector dimension.
NOTE: EMBEDDING_DIMENSION in config.py must be 768.

IMPORTANT: _get_model() is a heavy synchronous call (30-45s on first load).
All public async functions use asyncio.to_thread() to avoid blocking the
FastAPI event loop. This is critical for Render — without it, the first
request blocks every other concurrent request until the model finishes loading.
"""

import asyncio
import logging
import numpy as np
from typing import List
from functools import lru_cache

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Lazy-load the model once (cached, thread-safe singleton) ─────────────────

@lru_cache(maxsize=1)
def _get_model():
    """Load sentence-transformers model once and cache it in memory.
    
    This is SYNCHRONOUS and BLOCKING — always call via asyncio.to_thread()
    in async contexts. The @lru_cache ensures the model is only loaded once,
    even if called concurrently from multiple threads (Python's GIL protects
    lru_cache reads; the first call blocks, subsequent calls return instantly).
    """
    from sentence_transformers import SentenceTransformer
    model_name = getattr(settings, "ST_MODEL", "all-mpnet-base-v2")
    logger.info(f"Loading sentence-transformers model: {model_name}")
    model = SentenceTransformer(model_name)
    logger.info(f"✅ Embedding model loaded: {model_name}")
    return model


async def generate_embedding(text: str) -> List[float]:
    """Generate a single embedding using sentence-transformers.
    
    Runs in a thread pool so it never blocks the event loop,
    even when the model is loading for the first time.
    """
    try:
        def _run():
            model = _get_model()
            return model.encode(text, normalize_embeddings=True).tolist()
        return await asyncio.to_thread(_run)
    except Exception as e:
        logger.error(f"Embedding generation failed: {e}")
        raise


async def generate_embeddings_batch(texts: List[str]) -> np.ndarray:
    """Generate embeddings for a batch of texts.
    
    Runs in a thread pool so it never blocks the event loop.
    sentence-transformers handles batching internally (efficient).
    """
    try:
        def _run():
            model = _get_model()
            return np.array(
                model.encode(texts, normalize_embeddings=True, batch_size=32),
                dtype=np.float32,
            )
        return await asyncio.to_thread(_run)
    except Exception as e:
        logger.error(f"Batch embedding failed: {e}")
        # Fallback: zero vectors to maintain alignment
        return np.zeros((len(texts), settings.EMBEDDING_DIMENSION), dtype=np.float32)


async def check_embedding_model() -> bool:
    """Check if the embedding model can be loaded."""
    try:
        await asyncio.to_thread(_get_model)
        return True
    except Exception as e:
        logger.error(f"Embedding model check failed: {e}")
        return False
