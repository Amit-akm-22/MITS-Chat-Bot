"""
Text chunking utilities for the RAG pipeline.
Splits documents into overlapping chunks for embedding.
"""

from typing import List


def split_text_into_chunks(
    text: str,
    chunk_size: int = 512,
    overlap: int = 50,
) -> List[str]:
    """
    Split text into overlapping chunks by character count.
    Tries to break at sentence boundaries for better semantic coherence.
    """
    if not text or not text.strip():
        return []

    text = text.strip()
    sentences = _split_into_sentences(text)
    chunks = []
    current_chunk = ""

    for sentence in sentences:
        if len(current_chunk) + len(sentence) + 1 <= chunk_size:
            current_chunk += (" " + sentence if current_chunk else sentence)
        else:
            if current_chunk:
                chunks.append(current_chunk.strip())
            # Start new chunk with overlap from previous
            if overlap > 0 and current_chunk:
                overlap_text = current_chunk[-overlap:]
                current_chunk = overlap_text + " " + sentence
            else:
                current_chunk = sentence

    if current_chunk.strip():
        chunks.append(current_chunk.strip())

    # Filter out tiny chunks
    return [c for c in chunks if len(c) >= 20]


def _split_into_sentences(text: str) -> List[str]:
    """Basic sentence splitting."""
    import re
    # Split on period, question mark, exclamation, or double newline
    parts = re.split(r'(?<=[.!?])\s+|\n\n+', text)
    return [p.strip() for p in parts if p.strip()]
