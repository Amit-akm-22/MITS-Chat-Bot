---
type: Section Index
title: Tables
description: All PostgreSQL + pgvector tables in the mits_chatbot database, grouped by concern.
resource: backend/app/models/database.py
tags: [postgres, pgvector, schema]
timestamp: 2026-07-04T00:00:00Z
---

# Tables

Physical tables in the `mits_chatbot` PostgreSQL database. The schema is defined in `backend/app/models/database.py` (SQLAlchemy) and created on startup via `Base.metadata.create_all`; the knowledge-graph tables also have an idempotent DDL script at `backend/scripts/migrations/001_knowledge_graph.sql`. Requires the `vector` and `pg_trgm` extensions.

## Retrieval corpus

| Table | Purpose |
|---|---|
| [documents](documents.md) | One row per ingested file/page — metadata and status. |
| [document_chunks](document_chunks.md) | The searchable corpus: text + 768-dim embedding + trust score. Hybrid (HNSW + tsvector) indexed. |

## Knowledge graph

| Table | Purpose |
|---|---|
| [kg_entities](kg_entities.md) | Canonical nodes (faculty, department, course, …). |
| [kg_relationships](kg_relationships.md) | Directed edges between entities. |
| [kg_extraction_log](kg_extraction_log.md) | Per-chunk extraction audit + idempotency guard. |

## Conversation & feedback

| Table | Purpose |
|---|---|
| [chat_history](chat_history.md) | One row per Q&A interaction. |
| [chat_feedback](chat_feedback.md) | Star ratings and failure categories per chat. |
| [faq_entries](faq_entries.md) | Curated Q&A that short-circuits the LLM. |

## Performance & analytics

| Table | Purpose |
|---|---|
| [semantic_cache](semantic_cache.md) | Vector-keyed cache of past LLM responses. |
| [analytics_events](analytics_events.md) | Generic usage/event telemetry. |

## Common columns

- `id` — `VARCHAR(36)` primary key, a UUID4 string generated application-side.
- `created_at` / `updated_at` — `TIMESTAMPTZ`, server-defaulted to `now()`.
- `embedding` — `vector(768)`, produced by [nomic-embed-text](../models/nomic_embed_text.md).
