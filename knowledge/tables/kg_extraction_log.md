---
type: PostgreSQL Table
title: kg_extraction_log
description: One row per chunk processed by entity extraction — idempotency guard and admin observability.
resource: backend/app/models/database.py
tags: [postgres, knowledge-graph, idempotency, observability]
timestamp: 2026-07-04T00:00:00Z
---

# kg_extraction_log

Audit trail for the graph-extraction pipeline. Serves two purposes: **idempotency** (a chunk with a `success` row is skipped on re-runs) and **observability** (powers the admin "Failed Extractions" panel).

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `chunk_id` | `VARCHAR(36)` UNIQUE, indexed | The processed [document_chunks](document_chunks.md) row. |
| `document_id` | `VARCHAR(36)` null, indexed | Parent document. |
| `status` | `VARCHAR(20)` indexed | `success` \| `failed` (default `success`). |
| `entities_found` | `INTEGER` (default 0) | Entities extracted from this chunk. |
| `relationships_found` | `INTEGER` (default 0) | Relationships extracted. |
| `model_used` | `VARCHAR(50)` null | e.g. `qwen2.5:7b`. |
| `error` | `TEXT` null | Failure detail, when `status = failed`. |
| `created_at` | `TIMESTAMPTZ` | `now()`. |

## Indexes

- **`ix_kg_extraction_chunk`** — UNIQUE on `chunk_id` — the idempotency key.
- B-tree on `status` and `document_id`.

## Related

Written by [Graph Maintenance](../runbooks/graph_maintenance.md); its outputs land in [kg_entities](kg_entities.md) and [kg_relationships](kg_relationships.md).
