"""
FAISS vector store with persistent storage and metadata tracking.
Supports add, search, delete, and full reindex operations.
"""

import faiss
import numpy as np
import json
import os
import logging
from pathlib import Path
from threading import Lock
from typing import Dict, List, Optional

from app.config import get_settings
from app.services.embeddings import generate_single_embedding

logger = logging.getLogger(__name__)
settings = get_settings()

_lock = Lock()


class VectorStore:
    """Thread-safe FAISS index with persistent metadata."""

    def __init__(self):
        self.index: Optional[faiss.IndexFlatIP] = None
        self.metadata: List[Dict] = []
        self.index_path = Path(settings.FAISS_INDEX_PATH)
        self.index_file = self.index_path / "index.faiss"
        self.metadata_file = self.index_path / "metadata.json"
        self._ensure_dirs()
        self._load_or_create()

    def _ensure_dirs(self):
        self.index_path.mkdir(parents=True, exist_ok=True)

    def _load_or_create(self):
        """Load existing index from disk or create a fresh one."""
        if self.index_file.exists() and self.metadata_file.exists():
            try:
                self.index = faiss.read_index(str(self.index_file))
                with open(self.metadata_file, "r", encoding="utf-8") as f:
                    self.metadata = json.load(f)
                logger.info(
                    f"Loaded FAISS index with {self.index.ntotal} vectors "
                    f"and {len(self.metadata)} metadata entries"
                )
            except Exception as e:
                logger.error(f"Failed to load FAISS index: {e}")
                self._create_new()
        else:
            self._create_new()

    def _create_new(self):
        """Create a fresh FAISS index."""
        self.index = faiss.IndexFlatIP(settings.EMBEDDING_DIMENSION)
        self.metadata = []
        logger.info(f"Created new FAISS index (dim={settings.EMBEDDING_DIMENSION})")

    def save(self):
        """Persist index and metadata to disk."""
        with _lock:
            faiss.write_index(self.index, str(self.index_file))
            with open(self.metadata_file, "w", encoding="utf-8") as f:
                json.dump(self.metadata, f, ensure_ascii=False, indent=2)
            logger.info(f"Saved FAISS index ({self.index.ntotal} vectors)")

    def add_documents(self, embeddings: np.ndarray, metadatas: List[Dict]):
        """
        Add document chunks to the index.
        
        Args:
            embeddings: (N, dim) numpy array of embeddings
            metadatas: list of dicts with keys: text, document_id, filename, chunk_index, source_url, category
        """
        with _lock:
            if embeddings.ndim == 1:
                embeddings = embeddings.reshape(1, -1)
            self.index.add(embeddings)
            self.metadata.extend(metadatas)
        self.save()
        logger.info(f"Added {len(metadatas)} chunks to index. Total: {self.index.ntotal}")

    def search(self, query: str, top_k: int = None) -> List[Dict]:
        """
        Semantic search against the index.
        
        Returns list of dicts: {text, document_id, filename, source_url, category, score}
        """
        if top_k is None:
            top_k = settings.TOP_K_RESULTS

        if self.index.ntotal == 0:
            logger.warning("Search called on empty index")
            return []

        query_embedding = generate_single_embedding(query).reshape(1, -1)

        with _lock:
            scores, indices = self.index.search(query_embedding, min(top_k, self.index.ntotal))

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue
            if score < settings.SIMILARITY_THRESHOLD:
                continue
            meta = self.metadata[idx].copy()
            meta["score"] = float(score)
            results.append(meta)

        return results

    def delete_by_document_id(self, document_id: str) -> int:
        """
        Remove all chunks belonging to a document.
        Rebuilds the index since FAISS IndexFlatIP doesn't support deletion.
        Returns the number of chunks removed.
        """
        with _lock:
            # Identify indices to keep
            keep_indices = [
                i for i, m in enumerate(self.metadata)
                if m.get("document_id") != document_id
            ]
            removed_count = len(self.metadata) - len(keep_indices)

            if removed_count == 0:
                return 0

            # Rebuild
            if keep_indices:
                all_vectors = faiss.rev_swig_ptr(
                    self.index.get_xb(), self.index.ntotal * settings.EMBEDDING_DIMENSION
                )
                all_vectors = np.array(all_vectors).reshape(self.index.ntotal, settings.EMBEDDING_DIMENSION)
                kept_vectors = all_vectors[keep_indices]
                kept_metadata = [self.metadata[i] for i in keep_indices]

                self.index = faiss.IndexFlatIP(settings.EMBEDDING_DIMENSION)
                self.index.add(kept_vectors)
                self.metadata = kept_metadata
            else:
                self._create_new()

        self.save()
        logger.info(f"Removed {removed_count} chunks for document {document_id}")
        return removed_count

    def get_stats(self) -> dict:
        """Return index statistics."""
        return {
            "total_vectors": self.index.ntotal if self.index else 0,
            "dimension": settings.EMBEDDING_DIMENSION,
            "metadata_count": len(self.metadata),
            "index_file_size_mb": (
                round(self.index_file.stat().st_size / 1024 / 1024, 2)
                if self.index_file.exists() else 0
            ),
        }

    def clear(self):
        """Wipe the entire index."""
        with _lock:
            self._create_new()
        self.save()
        logger.info("FAISS index cleared")


# ── Singleton ────────────────────────────────────────────
_vector_store: Optional[VectorStore] = None


def get_vector_store() -> VectorStore:
    """Return the singleton VectorStore instance."""
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStore()
    return _vector_store
