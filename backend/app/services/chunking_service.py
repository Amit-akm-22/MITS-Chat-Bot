"""
Semantic Chunking Service — Markdown-Entity-Aware + Recursive Fallback.

Strategy (priority order):
  1. Markdown-Entity Split: If document contains '### ' headings (e.g. faculty profiles),
     each heading block is treated as ONE atomic chunk regardless of separator boundaries.
     This ensures each faculty member's full profile (name, qualifications, research, contact)
     lands in a single, self-contained vector chunk.

  2. Section Split: If document contains '## ' headings, split at section boundaries,
     keeping each section intact.

  3. Recursive Character Split: Industry-standard fallback for unstructured text.
     Splits at \\n\\n → \\n → '. ' → ' ' boundaries with overlap.

Why this matters for RAG:
  - A faculty profile split across 2 chunks means neither chunk alone answers "who is X?"
  - Atomic entity chunks = 1 question about a person → 1 chunk with ALL their data
"""

import re
import logging
from typing import List

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Public API ────────────────────────────────────────────

def semantic_chunk(text: str, max_chunk_size: int = None) -> List[str]:
    """
    Intelligently chunk text using the best strategy for the document structure.

    Automatically detects markdown entity documents (faculty profiles, staff lists)
    and uses entity-aware splitting. Falls back to recursive character splitting
    for unstructured content.
    """
    if not text or not text.strip():
        return []

    max_size = max_chunk_size or settings.CHUNK_SIZE
    overlap = settings.CHUNK_OVERLAP
    stripped = text.strip()

    # Count heading types to pick strategy
    entity_headings = len(re.findall(r'^### .+', stripped, re.MULTILINE))
    section_headings = len(re.findall(r'^## .+', stripped, re.MULTILINE))

    if entity_headings >= 2:
        # Strategy 1: Markdown entity-aware (faculty profiles, staff lists, etc.)
        logger.debug(f"Using entity-aware chunking ({entity_headings} '###' entities found)")
        chunks = _entity_aware_chunk(stripped, max_size, overlap)
    elif section_headings >= 2:
        # Strategy 2: Section-aware (multi-topic documents)
        logger.debug(f"Using section-aware chunking ({section_headings} '##' sections found)")
        chunks = _section_aware_chunk(stripped, max_size, overlap)
    else:
        # Strategy 3: Recursive character splitting (unstructured text)
        logger.debug("Using recursive character chunking (unstructured text)")
        chunks = _recursive_split(stripped, max_size, overlap, ["\n\n", "\n", ". ", " ", ""])

    # Final cleanup: remove empty/tiny fragments
    result = [c.strip() for c in chunks if len(c.strip()) >= 15]
    logger.info(f"Chunked into {len(result)} chunks (max_size={max_size}, overlap={overlap})")
    return result


# ── Strategy 1: Markdown Entity-Aware ────────────────────

def _entity_aware_chunk(text: str, max_size: int, overlap: int) -> List[str]:
    """
    Split text at '### ' boundaries, treating each heading block as one entity.

    Each entity block contains everything from its '### Heading' up to the next
    '### Heading' or end of document. This keeps faculty profiles atomic.

    If an entity block exceeds max_size, it's recursively split but with the
    heading prepended to every sub-chunk so context is never lost.
    """
    # Split on ### boundaries, keeping the delimiter with the content
    pattern = re.compile(r'(?=^### )', re.MULTILINE)
    entity_blocks = pattern.split(text)

    # Separate the document preamble (everything before first ###) from entity blocks
    preamble = ""
    entities = []

    for block in entity_blocks:
        block = block.strip()
        if not block:
            continue
        if block.startswith("### "):
            # Clean up trailing separators (--- lines)
            block = re.sub(r'\n---\s*$', '', block).strip()
            entities.append(block)
        else:
            # This is the preamble (title, intro text, YAML frontmatter)
            preamble = block

    chunks = []

    # Handle preamble: split it normally or skip if it's just frontmatter
    if preamble:
        # Strip YAML frontmatter (--- ... ---) from preamble — it's metadata, not content
        preamble_clean = re.sub(r'^---\n.*?\n---\n', '', preamble, flags=re.DOTALL).strip()
        if preamble_clean and len(preamble_clean) >= 50:
            if len(preamble_clean) <= max_size:
                chunks.append(preamble_clean)
            else:
                chunks.extend(_recursive_split(preamble_clean, max_size, overlap, ["\n\n", "\n", ". ", " ", ""]))

    # Handle each entity block
    for entity in entities:
        if len(entity) <= max_size:
            # Fits in one chunk — perfect, this is the goal
            chunks.append(entity)
        else:
            # Entity is larger than max_size — split but preserve heading context
            heading_match = re.match(r'^(### .+?)$', entity, re.MULTILINE)
            heading = heading_match.group(1) if heading_match else ""
            body = entity[len(heading):].strip() if heading else entity

            sub_chunks = _recursive_split(body, max_size - len(heading) - 2, overlap, ["\n\n", "\n", ". ", " ", ""])
            for i, sub in enumerate(sub_chunks):
                # Prepend heading to every sub-chunk so context is never lost
                if heading and i == 0:
                    chunks.append(f"{heading}\n\n{sub}")
                elif heading:
                    chunks.append(f"{heading} (continued)\n\n{sub}")
                else:
                    chunks.append(sub)

    return chunks


# ── Strategy 2: Section-Aware ─────────────────────────────

def _section_aware_chunk(text: str, max_size: int, overlap: int) -> List[str]:
    """
    Split text at '## ' boundaries. Each section is kept intact or recursively
    split if it exceeds max_size.
    """
    pattern = re.compile(r'(?=^## )', re.MULTILINE)
    section_blocks = pattern.split(text)

    chunks = []
    for block in section_blocks:
        block = block.strip()
        if not block:
            continue
        if len(block) <= max_size:
            chunks.append(block)
        else:
            # Section is too big — check if it has ### sub-entities
            entity_count = len(re.findall(r'^### .+', block, re.MULTILINE))
            if entity_count >= 2:
                sub_chunks = _entity_aware_chunk(block, max_size, overlap)
                chunks.extend(sub_chunks)
            else:
                sub_chunks = _recursive_split(block, max_size, overlap, ["\n\n", "\n", ". ", " ", ""])
                chunks.extend(sub_chunks)

    return chunks


# ── Strategy 3: Recursive Character Split ────────────────

def _recursive_split(text: str, max_size: int, overlap: int, separators: List[str]) -> List[str]:
    """
    Recursively split text by decreasing separator priority, then merge with overlap.
    Industry-standard approach matching LangChain's RecursiveCharacterTextSplitter.
    """
    if len(text) <= max_size:
        return [text]

    # Find the best separator present in text
    separator = separators[-1]
    new_separators: List[str] = []

    for i, sep in enumerate(separators):
        if sep == "":
            separator = sep
            break
        if sep in text:
            separator = sep
            new_separators = separators[i + 1:]
            break

    splits = list(text) if separator == "" else text.split(separator)

    chunks: List[str] = []
    current_doc: List[str] = []
    current_length = 0

    for split in splits:
        split_len = len(split)

        # Single split too large → recurse deeper
        if split_len > max_size:
            if current_doc:
                merged = separator.join(current_doc)
                if merged:
                    chunks.append(merged)
                current_doc, current_length = _apply_overlap(current_doc, separator, overlap)

            sub_chunks = _recursive_split(split, max_size, overlap, new_separators)
            chunks.extend(sub_chunks)
            continue

        # Adding this split would overflow → flush current, set up overlap
        sep_len = len(separator) if current_doc else 0
        if current_length + sep_len + split_len > max_size:
            if current_doc:
                merged = separator.join(current_doc)
                if merged:
                    chunks.append(merged)
                current_doc, current_length = _apply_overlap(current_doc, separator, overlap)

        current_doc.append(split)
        current_length += (len(separator) if len(current_doc) > 1 else 0) + split_len

    if current_doc:
        merged = separator.join(current_doc)
        if merged:
            chunks.append(merged)

    return chunks


def _apply_overlap(current_doc: List[str], separator: str, overlap: int):
    """Backtrack through current_doc to build the overlap window for the next chunk."""
    overlap_length = 0
    overlap_docs: List[str] = []

    for doc in reversed(current_doc):
        doc_len = len(doc)
        sep_len = len(separator) if overlap_docs else 0
        if overlap_length + doc_len + sep_len > overlap:
            break
        overlap_docs.insert(0, doc)
        overlap_length += doc_len + sep_len

    return overlap_docs, overlap_length
