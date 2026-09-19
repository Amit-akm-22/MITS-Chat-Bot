"""
Knowledge-Graph Entity Extractor.

Pipeline position (extends ingestion, does NOT replace it):

    Chunk → [Entity Extraction] → Knowledge Graph → Embeddings → Retrieval

Responsibilities:
  1. LLM-assisted extraction of entities + relationships from a chunk (Ollama 7B).
  2. Name normalization & alias merging (so "IT Department", "Dept. of IT" and
     "Information Technology Department" collapse to ONE node).
  3. Idempotent, dedup-safe persistence into kg_entities / kg_relationships.

Design notes:
  - Pure functions (normalize_name, canonical_key, parse_extraction) carry no I/O
    and are unit-tested directly.
  - The graph is intentionally Postgres-only (no Neo4j). Traversal lives in
    graph_retriever.py using SQL.
"""

import re
import json
import logging
import uuid
from typing import Dict, List, Optional, Tuple

import httpx
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.database import (
    Entity, Relationship, GraphExtractionLog, DocumentChunk,
    ENTITY_TYPES, RELATIONSHIP_TYPES,
)

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Normalization ────────────────────────────────────────
# Domain abbreviation expansions. Applied token-wise BEFORE building the
# canonical dedup key so "Dept. of IT" and "Information Technology Department"
# resolve to the same key.
_ABBREVIATIONS = {
    "dept": "department",
    "dept.": "department",
    "it": "information technology",
    "cse": "computer science engineering",
    "cs": "computer science",
    "ece": "electronics communication engineering",
    "ee": "electrical engineering",
    "me": "mechanical engineering",
    "ce": "civil engineering",
    "iot": "internet of things",
    "ai": "artificial intelligence",
    "ml": "machine learning",
    "mca": "master computer applications",
    "mba": "master business administration",
    "btech": "bachelor technology",
    "b.tech": "bachelor technology",
    "mtech": "master technology",
    "m.tech": "master technology",
    "phd": "doctor philosophy",
    "ph.d": "doctor philosophy",
    "prof": "professor",
    "prof.": "professor",
    "dr": "doctor",
    "dr.": "doctor",
    "mits": "madhav institute technology science",
    "cdc": "career development cell",
}

# Tokens stripped from the canonical key — they carry no identity and otherwise
# defeat token-set matching ("department of IT" vs "IT department").
_STOPWORDS = {"of", "the", "for", "and", "a", "an", "to", "in", "&", "at"}

# Honorific / title prefixes stripped from the FRONT of a name only.
_TITLE_PREFIXES = ("dr", "prof", "mr", "mrs", "ms", "shri", "smt", "er")


def normalize_name(name: str) -> str:
    """Cleaned, lowercased surface form: punctuation stripped, whitespace collapsed."""
    if not name:
        return ""
    n = name.strip().lower()
    n = re.sub(r"[^\w\s.&-]", " ", n)        # drop quotes/brackets, keep . & -
    n = re.sub(r"\s+", " ", n).strip()
    return n


def canonical_key(name: str) -> str:
    """
    Deduplication key — order-independent, abbreviation-expanded token set.

    "IT Department"                        → "department information technology"
    "Dept. of IT"                          → "department information technology"
    "Information Technology Department"    → "department information technology"

    Used as kg_entities.canonical_name so the DB unique index (canonical_name, type)
    enforces dedup. NOT meant for display — that's the `name` field.
    """
    n = normalize_name(name)
    if not n:
        return ""
    tokens: List[str] = []
    for raw in n.replace("-", " ").split():
        tok = raw.strip(".")
        tok = _ABBREVIATIONS.get(tok, _ABBREVIATIONS.get(raw, tok))
        tokens.extend(tok.split())
    # Drop stopwords, dedupe, sort → order-independent key.
    meaningful = sorted({t for t in tokens if t and t not in _STOPWORDS})
    return " ".join(meaningful)


def display_name(name: str) -> str:
    """Human-readable form for storage as Entity.name (title-cased, titles kept)."""
    n = normalize_name(name)
    if not n:
        return name.strip()
    # Title-case but preserve known all-caps acronyms as-is when short.
    return " ".join(w.upper() if len(w) <= 3 and w.isalpha() else w.capitalize()
                     for w in n.split())


def _better_display(a: str, b: str) -> str:
    """Prefer the longer, more descriptive surface form as the node's display name."""
    return a if len(a) >= len(b) else b


# ── LLM Extraction Prompt ────────────────────────────────

_EXTRACTION_SYSTEM = (
    "You are an information-extraction engine for a university knowledge graph. "
    "You read a passage about MITS Gwalior and output ONLY strict JSON."
)

_EXTRACTION_PROMPT = """Extract entities and relationships from the passage below.

Allowed entity types (use EXACTLY these strings):
{entity_types}

Allowed relationship types (use EXACTLY these strings):
{relationship_types}

Rules:
- Only extract entities explicitly named in the passage. Do NOT invent any.
- Use the entity's full name where the passage provides it.
- "source" and "target" in relationships MUST be names you listed in "entities".
- confidence is 0.0-1.0 (how clearly the passage states the relationship).
- If nothing relevant is present, return empty arrays.

Return ONLY this JSON (no prose, no markdown fences):
{{
  "entities": [{{"name": "Dr. Praveen Bansal", "type": "faculty"}}],
  "relationships": [{{"source": "Dr. Praveen Bansal", "target": "Artificial Intelligence", "type": "teaches", "confidence": 0.9}}]
}}

Passage:
\"\"\"
{passage}
\"\"\"
"""


def _build_prompt(text: str) -> str:
    return _EXTRACTION_PROMPT.format(
        entity_types=", ".join(ENTITY_TYPES),
        relationship_types=", ".join(RELATIONSHIP_TYPES),
        passage=text.strip()[:3500],   # cap to keep extraction prompt within context
    )


# Relationship-type synonyms the LLM commonly emits, mapped to our closed set.
_REL_SYNONYMS = {
    "teach": "teaches", "teaches": "teaches", "instructs": "teaches",
    "offer": "offers", "offers": "offers", "provides_course": "offers",
    "belongs_to": "belongs_to", "part_of": "belongs_to", "member_of": "belongs_to",
    "works_in": "belongs_to", "affiliated_with": "belongs_to",
    "participated_in": "participated_in", "participates_in": "participated_in",
    "recruited_at": "participated_in", "hired_in": "participated_in",
    "related_to": "related_to", "relates_to": "related_to", "associated_with": "related_to",
    "organized": "organized", "organised": "organized", "hosts": "organized", "conducted": "organized",
    "located_in": "located_in", "located_at": "located_in", "situated_in": "located_in",
    "conducts_research_in": "conducts_research_in", "researches": "conducts_research_in",
    "provides": "provides", "offers_service": "provides",
    "mentions": "mentions", "references": "mentions",
}


def parse_extraction(raw: str) -> Dict[str, List[Dict]]:
    """
    Parse + validate the LLM's JSON output into a clean {entities, relationships} dict.

    Pure function — no I/O. Tolerant of markdown fences, <think> blocks, and
    trailing prose. Drops anything that fails type validation.
    """
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned.strip(), flags=re.MULTILINE)
    cleaned = re.sub(r"```\s*$", "", cleaned, flags=re.MULTILINE).strip()

    data = None
    try:
        start, end = cleaned.find("{"), cleaned.rfind("}") + 1
        if 0 <= start < end:
            data = json.loads(cleaned[start:end])
    except (json.JSONDecodeError, ValueError):
        data = None

    if not isinstance(data, dict):
        return {"entities": [], "relationships": []}

    entities: List[Dict] = []
    seen_keys = set()
    for ent in data.get("entities", []) or []:
        if not isinstance(ent, dict):
            continue
        name = str(ent.get("name", "")).strip()
        etype = str(ent.get("type", "")).strip().lower().replace(" ", "_")
        if not name or etype not in ENTITY_TYPES:
            continue
        key = (canonical_key(name), etype)
        if not key[0] or key in seen_keys:
            continue
        seen_keys.add(key)
        entities.append({"name": name, "type": etype})

    valid_names = {e["name"] for e in entities}
    relationships: List[Dict] = []
    seen_edges = set()
    for rel in data.get("relationships", []) or []:
        if not isinstance(rel, dict):
            continue
        src = str(rel.get("source", "")).strip()
        tgt = str(rel.get("target", "")).strip()
        rtype = str(rel.get("type", "")).strip().lower().replace(" ", "_")
        rtype = _REL_SYNONYMS.get(rtype, rtype)
        if not src or not tgt or src == tgt or rtype not in RELATIONSHIP_TYPES:
            continue
        # Endpoints must be among the extracted entities (no dangling edges).
        if src not in valid_names or tgt not in valid_names:
            continue
        try:
            conf = float(rel.get("confidence", 0.5))
        except (TypeError, ValueError):
            conf = 0.5
        conf = max(0.0, min(1.0, conf))
        edge = (canonical_key(src), canonical_key(tgt), rtype)
        if edge in seen_edges:
            continue
        seen_edges.add(edge)
        relationships.append({"source": src, "target": tgt, "type": rtype, "confidence": conf})

    return {"entities": entities, "relationships": relationships}


# ── LLM Call ─────────────────────────────────────────────

async def extract_graph_from_text(text: str) -> Dict[str, List[Dict]]:
    """Call Ollama (extraction model) and return validated {entities, relationships}."""
    if not text or len(text.strip()) < 30:
        return {"entities": [], "relationships": []}

    payload = {
        "model": settings.GRAPH_EXTRACTION_MODEL,
        "prompt": _build_prompt(text),
        "system": _EXTRACTION_SYSTEM,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.0, "num_predict": 1024, "num_ctx": 8192},
    }
    try:
        async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
            resp = await client.post(f"{settings.OLLAMA_BASE_URL}/api/generate", json=payload)
            resp.raise_for_status()
            raw = resp.json().get("response", "")
            return parse_extraction(raw)
    except Exception as e:
        logger.warning(f"Graph extraction LLM call failed: {e}")
        raise


# ── Persistence (dedup-safe) ─────────────────────────────

async def _get_or_create_entity(db: AsyncSession, name: str, etype: str) -> Optional[Entity]:
    """
    Resolve a surface form to a canonical Entity, creating it if new.

    Dedup is keyed on (canonical_name, type). Concurrent extraction workers may
    race on the unique index — we recover from IntegrityError by re-querying.
    """
    ckey = canonical_key(name)
    if not ckey:
        return None

    existing = (await db.execute(
        select(Entity).where(Entity.canonical_name == ckey, Entity.type == etype)
    )).scalar_one_or_none()

    disp = display_name(name)

    if existing:
        # Merge: record alias, bump mention count, keep the most descriptive name.
        aliases = list(existing.aliases or [])
        if disp not in aliases:
            aliases.append(disp)
            existing.aliases = aliases
        existing.mention_count = (existing.mention_count or 1) + 1
        existing.name = _better_display(existing.name, disp)
        return existing

    entity = Entity(
        id=str(uuid.uuid4()),
        name=disp,
        type=etype,
        canonical_name=ckey,
        aliases=[disp],
        mention_count=1,
    )
    db.add(entity)
    try:
        async with db.begin_nested():   # savepoint isolates a possible unique-violation
            await db.flush()
    except IntegrityError:
        # Lost the race — another worker inserted it. Re-fetch the winner.
        entity = (await db.execute(
            select(Entity).where(Entity.canonical_name == ckey, Entity.type == etype)
        )).scalar_one_or_none()
    return entity


async def _upsert_relationship(
    db: AsyncSession, source_id: str, target_id: str, rtype: str,
    confidence: float, document_id: Optional[str], chunk_id: Optional[str],
) -> bool:
    """Insert an edge, or strengthen it if (source, target, type) already exists."""
    existing = (await db.execute(
        select(Relationship).where(
            Relationship.source_entity_id == source_id,
            Relationship.target_entity_id == target_id,
            Relationship.relationship_type == rtype,
        )
    )).scalar_one_or_none()

    if existing:
        existing.mention_count = (existing.mention_count or 1) + 1
        existing.confidence = max(existing.confidence or 0.0, confidence)
        return False

    rel = Relationship(
        id=str(uuid.uuid4()),
        source_entity_id=source_id,
        target_entity_id=target_id,
        relationship_type=rtype,
        confidence=confidence,
        source_document=document_id,
        source_chunk_id=chunk_id,
    )
    db.add(rel)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError:
        return False   # concurrent insert won the race; edge now exists
    return True


async def store_graph(
    db: AsyncSession,
    extraction: Dict[str, List[Dict]],
    document_id: Optional[str] = None,
    chunk_id: Optional[str] = None,
) -> Tuple[int, int]:
    """
    Persist a parsed extraction. Returns (new_entities, new_relationships).

    Idempotent at the graph level: re-storing the same extraction merges aliases
    and bumps counters rather than duplicating nodes/edges.
    """
    name_to_entity: Dict[str, Entity] = {}
    new_entities = 0

    for ent in extraction.get("entities", []):
        before = await db.execute(
            select(func.count(Entity.id)).where(
                Entity.canonical_name == canonical_key(ent["name"]),
                Entity.type == ent["type"],
            )
        )
        was_present = (before.scalar() or 0) > 0
        entity = await _get_or_create_entity(db, ent["name"], ent["type"])
        if entity is None:
            continue
        name_to_entity[ent["name"]] = entity
        if not was_present:
            new_entities += 1

    new_rels = 0
    for rel in extraction.get("relationships", []):
        src = name_to_entity.get(rel["source"])
        tgt = name_to_entity.get(rel["target"])
        if not src or not tgt or src.id == tgt.id:
            continue
        if await _upsert_relationship(
            db, src.id, tgt.id, rel["type"], rel["confidence"], document_id, chunk_id
        ):
            new_rels += 1

    return new_entities, new_rels


# ── Chunk / Document orchestration ───────────────────────

async def _already_extracted(db: AsyncSession, chunk_id: str) -> bool:
    row = (await db.execute(
        select(GraphExtractionLog.id).where(
            GraphExtractionLog.chunk_id == chunk_id,
            GraphExtractionLog.status == "success",
        )
    )).scalar_one_or_none()
    return row is not None


async def _log_extraction(
    db: AsyncSession, chunk_id: str, document_id: Optional[str],
    status: str, n_ent: int, n_rel: int, error: Optional[str] = None,
):
    """Idempotent upsert into kg_extraction_log (one row per chunk)."""
    existing = (await db.execute(
        select(GraphExtractionLog).where(GraphExtractionLog.chunk_id == chunk_id)
    )).scalar_one_or_none()
    if existing:
        existing.status = status
        existing.entities_found = n_ent
        existing.relationships_found = n_rel
        existing.model_used = settings.GRAPH_EXTRACTION_MODEL
        existing.error = error
    else:
        db.add(GraphExtractionLog(
            id=str(uuid.uuid4()),
            chunk_id=chunk_id,
            document_id=document_id,
            status=status,
            entities_found=n_ent,
            relationships_found=n_rel,
            model_used=settings.GRAPH_EXTRACTION_MODEL,
            error=error,
        ))


async def extract_and_store_chunk(
    db: AsyncSession, chunk_id: str, text: str, document_id: Optional[str] = None,
    *, force: bool = False,
) -> Tuple[int, int]:
    """Extract + persist the graph for a single chunk. Skips already-done chunks."""
    if not force and await _already_extracted(db, chunk_id):
        return (0, 0)
    try:
        extraction = await extract_graph_from_text(text)
        n_ent, n_rel = await store_graph(db, extraction, document_id, chunk_id)
        await _log_extraction(db, chunk_id, document_id, "success", n_ent, n_rel)
        return (n_ent, n_rel)
    except Exception as e:
        logger.error(f"Chunk {chunk_id} graph extraction failed: {e}")
        await _log_extraction(db, chunk_id, document_id, "failed", 0, 0, error=str(e)[:500])
        return (0, 0)


async def extract_and_store_for_document(
    db: AsyncSession, document_id: str, *, force: bool = False,
) -> Dict[str, int]:
    """
    Build graph for every chunk of a document. Designed for Celery/background use.

    Commits incrementally so a long document doesn't lose all progress on failure.
    """
    if not settings.GRAPH_EXTRACTION_ENABLED:
        return {"chunks": 0, "entities": 0, "relationships": 0}

    chunks = (await db.execute(
        select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    )).scalars().all()

    total_ent = total_rel = processed = 0
    for chunk in chunks:
        n_ent, n_rel = await extract_and_store_chunk(
            db, chunk.id, chunk.chunk_text, document_id, force=force
        )
        total_ent += n_ent
        total_rel += n_rel
        processed += 1
        await db.commit()   # checkpoint after each chunk

    logger.info(
        f"Graph built for doc {document_id}: {processed} chunks → "
        f"{total_ent} new entities, {total_rel} new relationships"
    )
    return {"chunks": processed, "entities": total_ent, "relationships": total_rel}
