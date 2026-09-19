# Knowledge Graph Layer — Architecture

> Status: **Phases 1–8 implemented.** Foundation (1–5) plus maintenance jobs (6),
> admin dashboard + APIs (7), and explainable responses (8).

This document describes the Cognee/GBrain-style knowledge-graph enhancement layered
on top of the existing MITS RAG stack. The guiding principle was **minimal
architectural disruption**: nothing in the existing retrieval path was removed —
the graph is an *additional signal*, fully toggleable via config.

## What changed vs. the old pipeline

```
BEFORE                          AFTER (graph is additive, dashed = new)
Query                           Query
  -> Expansion                    -> Expansion (query_rewriter)
  -> Hybrid Retrieval             -> Graph Expansion ............ NEW (graph_retriever)
  -> Reranking                    -> Hybrid Retrieval + Graph RRF  (pgvector_store)
  -> LLM                          -> Reranking (unchanged)
                                  -> LLM (unchanged)

Ingestion                       Ingestion
  Chunk -> Embed -> Store          Chunk -> Embed -> Store
                                   -> [Celery] Entity Extraction .. NEW (graph_extractor)
                                      -> Knowledge Graph
```

The graph never replaces vector/BM25 retrieval; it is fused **alongside** them via
Reciprocal Rank Fusion, then the existing cross-encoder reranks the merged set.

## Data model (Postgres only — no Neo4j)

Three tables, created by `Base.metadata.create_all` (and mirrored in the explicit
`scripts/migrations/001_knowledge_graph.sql`):

| Table | Purpose |
|-------|---------|
| `kg_entities` | Canonical nodes (faculty, department, course, …). `canonical_name` is the normalized dedup key; `name` is the display form; `aliases` holds every surface form seen. Unique on `(canonical_name, type)`. |
| `kg_relationships` | Directed edges `source --[type]--> target` with `confidence`. Unique on `(source, target, type)` — re-extraction strengthens, never duplicates. |
| `kg_extraction_log` | One row per chunk → idempotency (skip done chunks) + powers the future "Failed Extractions" admin panel. |

Entity types and relationship types are **closed sets** defined in
`app/models/database.py` (`ENTITY_TYPES`, `RELATIONSHIP_TYPES`); the extractor
validates every LLM output against them.

## Entity resolution / deduplication

The hardest part of any KG. We resolve aliases without an external entity-linker:

- `canonical_key(name)` builds an **order-independent, abbreviation-expanded token
  set**. So `"IT Department"`, `"Dept. of IT"`, and `"Information Technology
  Department"` all map to `"department information technology"` and collapse to one
  node (enforced by the DB unique index).
- `display_name(name)` produces the human-readable label stored in `name`; the
  longest surface form seen wins.
- Abbreviation and stopword tables live in `graph_extractor.py` and are
  MITS-domain-specific (`cse`, `iot`, `cdc`, `prof`, …).

## Extraction pipeline (Phase 2)

`graph_extractor.py`:

1. `extract_graph_from_text(text)` → calls Ollama (`GRAPH_EXTRACTION_MODEL`,
   default `qwen2.5:7b`) with `format=json` and a strict schema prompt.
2. `parse_extraction(raw)` → **pure function**: strips `<think>`/markdown fences,
   validates types, maps relationship synonyms (`provides_course` → `offers`),
   drops dangling edges (endpoints must be extracted entities), dedupes.
3. `store_graph(...)` → dedup-safe upserts. Concurrent Celery workers are handled
   via `begin_nested()` savepoints + `IntegrityError` recovery.

Triggering (chosen: **Celery background**, so ingestion stays fast):
- `ingest_document`, `ingest_markdown_file`, `crawl_and_ingest` call
  `enqueue_graph_extraction(document_id)` **after commit**.
- `extract_graph_task` (Celery) runs `extract_and_store_for_document`, committing
  per chunk. Idempotent via `kg_extraction_log`.
- If no broker/worker is up, enqueue is a logged no-op — run
  `python -m scripts.build_graph` to backfill.

## Graph retrieval (Phase 3)

`graph_retriever.py` — pure SQL traversal (no networkx in the hot path):

- `find_entities_by_name` — fuzzy-matches query terms to seed entities via
  `pg_trgm` similarity on `canonical_name`.
- `retrieve_related_entities` — BFS over `kg_relationships` up to `GRAPH_MAX_HOPS`
  (edges treated undirected for recall).
- `retrieve_relationship_context` — renders edges into **fact chunks**
  (`"Dr. X teaches Artificial Intelligence."`) shaped exactly like vector/BM25
  results, plus a `reasoning` payload for future explainable answers.
- `expand_query_with_graph` — returns neighbouring entity names to enrich the
  retrieval query (e.g. `"highest package"` pulls in `Career Development Cell`,
  recruiter names).

## Fusion (Phase 4)

`pgvector_store.hybrid_search` gained an optional `graph_results` arg and a generic
`_rrf_fuse(signals, top_k)`:

- **Backward compatible**: with no graph results it is the prior semantic+keyword RRF.
- With graph results it fuses three signals using configurable weights:
  `VECTOR_WEIGHT=0.4`, `BM25_WEIGHT=0.3`, `GRAPH_WEIGHT=0.3`.
- Trust boosting is unchanged: Golden Knowledge (×1.60) still wins; graph facts use
  `trust_score=0.6` (no boost) so they compete purely on relevance.

## Pipeline integration (Phase 5)

`graph.py` gained `graph_expand_node`, inserted between `rewrite` and `retrieve`:

```
classify -> [greeting/oos shortcut] -> load_memory -> rewrite
          -> graph_expand (NEW) -> retrieve(+graph fusion) -> rerank -> generate -> validate
```

The node is **fully defensive** — any failure (empty graph, DB error) logs a warning
and degrades to plain hybrid retrieval. The reasoning chain is carried in state
(`reasoning_chain`) ready for Phase 8.

## Configuration (`app/config.py`)

| Setting | Default | Meaning |
|---------|---------|---------|
| `GRAPH_RETRIEVAL_ENABLED` | `True` | Fuse graph signal into retrieval |
| `GRAPH_EXTRACTION_ENABLED` | `True` | Extract entities during ingestion |
| `GRAPH_EXTRACTION_MODEL` | `qwen2.5:7b` | Extraction LLM |
| `GRAPH_MAX_HOPS` | `2` | Neighbourhood depth |
| `GRAPH_MAX_ENTITIES_PER_QUERY` | `8` | Seed entities per query |
| `GRAPH_MAX_CONTEXT_CHUNKS` | `6` | Graph facts fed to RRF |
| `GRAPH_ENTITY_FUZZY_THRESHOLD` | `0.35` | `pg_trgm` floor |
| `VECTOR_WEIGHT` / `BM25_WEIGHT` / `GRAPH_WEIGHT` | `0.4 / 0.3 / 0.3` | RRF weights |

To disable the entire layer with zero code change: set
`GRAPH_RETRIEVAL_ENABLED=false` and `GRAPH_EXTRACTION_ENABLED=false`.

## How to bring it up

1. **Migrate**: tables auto-create on startup, or run
   `psql -f backend/scripts/migrations/001_knowledge_graph.sql`.
2. **Install deps**: `networkx==3.3` added to `requirements.in` (used by Phase 6/7).
3. **Backfill the graph** from existing chunks (graph starts empty):
   `cd backend && python -m scripts.build_graph` (needs Ollama running).
4. **Verify retrieval**: ask *"Which faculty teach AI?"* — logs should show
   `Graph expansion: N facts, M related entities` and citations should include a
   `Knowledge Graph` source.

## Tests

`backend/tests/test_knowledge_graph.py` covers the pure logic (no DB/Ollama):
normalization & dedup-key equivalence, extraction parsing/validation, and RRF fusion
(merge/dedup, trust ordering, graph-signal weighting). Run:
`cd backend && pytest tests/test_knowledge_graph.py -v`.

## Phase 6 — Maintenance jobs

`graph_maintenance.py` (pure-SQL; `compute_health_score` is a pure, tested function):

- `deduplicate_entities` — merges near-duplicate same-type nodes (trigram ≥ 0.92),
  repointing edges and dissolving any duplicate edges created by the merge.
- `cleanup_relationships` — drops self-loops and weak single-mention edges.
- `detect_orphans` — finds (optionally deletes singleton) disconnected nodes.
- `refresh_embeddings` — backfills canonical-name embeddings.
- `consistency_check` — metrics + 0-100 health score.
- `run_nightly_maintenance` — orchestrates all of the above.

Scheduling (two options, use ONE):
- **Celery beat** — `graph_maintenance_task` runs at 02:30 IST via
  `celery_app.beat_schedule`. Deploy `deployment/systemd/mits-celery-beat.service`.
- **OS cron** — `deployment/cron/mits-graph-maintenance.cron` calls
  `python -m scripts.run_maintenance`.

## Phase 7 — Admin dashboard + APIs

`app/api/graph_admin.py` (prefix `/api/admin/graph`, reuses the admin JWT):
`/stats`, `/top-entities`, `/duplicates`, `/failed-extractions`, `/search`,
`/entity/{id}` (relationship explorer), `POST /maintenance` (Celery, falls back to a
background task).

Frontend — a "Knowledge Graph" section was added to **both** admin UIs:
- `frontend-v2` (Next.js, **deployed** per docker-compose):
  `components/admin/KnowledgeGraphPanel.tsx`, wired into `app/admin/page.tsx`.
- `frontend` (Vite, legacy): `components/admin/KnowledgeGraphPanel.jsx`.

Shows health score, entity/relationship counts, type breakdowns, top-connected
entities, duplicate candidates, failed extractions, a relationship explorer, and a
"Run Maintenance" button.

## Phase 8 — Explainable responses

- `build_rag_prompt` splits graph-derived chunks (`source_type == "graph"`) out of
  the generic sources and renders them in a dedicated **KNOWLEDGE GRAPH
  RELATIONSHIPS** block with an instruction to reason over them step by step
  ("X teaches AI, and AI is part of the IT Department, so …").
- `ChatResponse.reasoning_chain` exposes the relationship steps
  (source → relation → target + confidence) to API clients, populated from the
  pipeline's `state["reasoning_chain"]`.

## Known follow-ups

- The `/chat/stream` endpoint still uses its own retrieval path without graph
  fusion (the deployed frontend uses non-streaming `/chat/`).
- Pre-existing (unrelated) bug: `ingestion_pipeline.crawl_and_ingest` references
  `text(...)` without importing it.
