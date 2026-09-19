---
type: PostgreSQL Table
title: document_chunks
description: The searchable RAG corpus — chunk text, 768-dim embedding, trust score. Hybrid-indexed (HNSW + tsvector).
resource: backend/app/models/database.py
tags: [postgres, pgvector, hybrid-search, embeddings, trust-score]
timestamp: 2026-07-04T00:00:00Z
---

# document_chunks

The core retrieval corpus. Every row is a semantically-chunked passage with a vector embedding and a trust score. This is the table [hybrid retrieval](../runbooks/hybrid_retrieval.md) searches.

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `document_id` | `VARCHAR(36)` FK, indexed | → [documents](documents.md).`id`, `ON DELETE CASCADE`. |
| `chunk_text` | `TEXT` | The passage. |
| `chunk_index` | `INTEGER` | Order within the parent document. |
| `category` | `VARCHAR(100)` null, indexed | Topical filter for scoped search. |
| `source_url` | `VARCHAR(1000)` null | Citation URL. |
| `filename` | `VARCHAR(500)` null | Citation filename. |
| `embedding` | `vector(768)` null | From [nomic-embed-text](../models/nomic_embed_text.md). |
| `trust_score` | `FLOAT` (default 0.5) | See [Trust Score](../metrics/trust_score.md). |
| `source_type` | `VARCHAR(30)` indexed | `golden_knowledge` \| `uploaded` \| `web_crawl`. |
| `created_at` | `TIMESTAMPTZ` | `now()`. |

## Indexes

- **`ix_chunks_embedding_hnsw`** — HNSW on `embedding`, `vector_cosine_ops`, `m=16`, `ef_construction=64`. Powers approximate-nearest-neighbor **semantic search**.
- **`ix_chunks_text_search`** — GIN on `to_tsvector('english', chunk_text)`. Powers **keyword (BM25-style) search**.
- B-tree indexes on `document_id`, `category`, `source_type`.

## How it's searched

`semantic_search` ranks by cosine distance (keeps rows with score ≥ `SIMILARITY_THRESHOLD = 0.35`); `keyword_search` ranks by `ts_rank`; `hybrid_search` fuses both (plus an optional graph signal) with [Reciprocal Rank Fusion + trust boosting](../runbooks/hybrid_retrieval.md). See `backend/app/services/pgvector_store.py`.

## Relationships

- **Many-to-one → [documents](documents.md)** on `document_id`.
- Chunks are the input to graph extraction → [kg_extraction_log](kg_extraction_log.md) references `chunk_id`.
