---
type: PostgreSQL Table
title: semantic_cache
description: Vector-keyed cache of prior LLM responses; a near-duplicate query returns a cached answer.
resource: backend/app/models/database.py
tags: [postgres, pgvector, cache, latency]
timestamp: 2026-07-04T00:00:00Z
---

# semantic_cache

Caches full LLM responses keyed by the query's **embedding**, not its exact text. An incoming query embedded and found within cosine range of a cached entry returns the stored response instantly — skipping retrieval and generation. Added in the pgvector semantic-caching work (commits `1a398f2`, `40156f4`).

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `query` | `TEXT` | The original query text (for inspection/debugging). |
| `embedding` | `vector(768)` null | Query embedding from [nomic-embed-text](../models/nomic_embed_text.md). |
| `response` | `JSON` | The cached response payload (answer, citations, model, …). |
| `created_at` | `TIMESTAMPTZ` | `now()`. |

## Indexes

- **`ix_semantic_cache_embedding`** — HNSW on `embedding`, `vector_cosine_ops`, `m=16`, `ef_construction=64`. Enables fast nearest-neighbor lookup of similar past queries.

## Notes

- Complements Redis-based exact-match/session caching; this table handles **semantic** near-duplicates.
- Cache hits should be excluded when measuring model [response time](../metrics/response_time_ms.md) — they are not representative of generation latency.
