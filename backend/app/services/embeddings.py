"""
Embedding Service — sentence-transformers (all-MiniLM-L6-v2, 384d).

On Render (no Ollama): uses sentence-transformers loaded locally.
On college GPU server: Ollama is preferred; swap EMBEDDING_BACKEND=ollama.

Model choice: all-MiniLM-L6-v2 (384d) is fast, lightweight, and good quality.
NOTE: EMBEDDING_DIMENSION in config.py must match — set to 384.
"""

import logging
import numpy as np
from typing import List
from functools import lru_cache

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Lazy-load the model once (cached) ───────────────────────────────────────

@lru_cache(maxsize=1)
def _get_model():
    """Load sentence-transformers model once and cache it in memory."""
    from sentence_transformers import SentenceTransformer
    model_name = getattr(settings, "ST_MODEL", "all-MiniLM-L6-v2")
    logger.info(f"Loading sentence-transformers model: {model_name}")
    model = SentenceTransformer(model_name)
    logger.info(f"✅ Embedding model loaded: {model_name}")
    return model


async def generate_embedding(text: str) -> List[float]:
    """Generate a single embedding using sentence-transformers."""
    try:
        model = _get_model()
        embedding = model.encode(text, normalize_embeddings=True)
        return embedding.tolist()
    except Exception as e:
        logger.error(f"Embedding generation failed: {e}")
        raise


async def generate_embeddings_batch(texts: List[str]) -> np.ndarray:
    """
    Generate embeddings for a batch of texts.
    sentence-transformers handles batching internally (efficient).
    """
    try:
        model = _get_model()
        embeddings = model.encode(texts, normalize_embeddings=True, batch_size=32)
        return np.array(embeddings, dtype=np.float32)
    except Exception as e:
        logger.error(f"Batch embedding failed: {e}")
        # Fallback: zero vectors to maintain alignment
        return np.zeros((len(texts), settings.EMBEDDING_DIMENSION), dtype=np.float32)


async def check_embedding_model() -> bool:
    """Check if the embedding model can be loaded."""
    try:
        _get_model()
        return True
    except Exception as e:
        logger.error(f"Embedding model check failed: {e}")
        return False
