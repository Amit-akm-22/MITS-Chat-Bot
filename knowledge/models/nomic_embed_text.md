---
type: Embedding Model
title: nomic-embed-text
description: 768-dimensional local text embedder used for chunks, the semantic cache, and entities.
resource: https://ollama.com/library/nomic-embed-text
tags: [model, embeddings, ollama, nomic, 768d]
timestamp: 2026-07-04T00:00:00Z
---

# nomic-embed-text

The single embedding model behind every `vector(768)` column in the database.

- **Ollama tag:** `nomic-embed-text` (config `EMBEDDING_MODEL`).
- **Dimension:** 768 (`EMBEDDING_DIMENSION`).

## What it embeds

| Consumer | Column | Purpose |
|---|---|---|
| [document_chunks](../tables/document_chunks.md) | `embedding` | Semantic search over the corpus. |
| [semantic_cache](../tables/semantic_cache.md) | `embedding` | Match near-duplicate queries. |
| [kg_entities](../tables/kg_entities.md) | `embedding` | Semantic entity dedup/matching. |

## Consistency requirement

All three tables must be embedded by **this same model at 768 dimensions** — cosine distance is only meaningful within one embedding space. Changing the embedder requires re-embedding every vector column and rebuilding the HNSW indexes.
