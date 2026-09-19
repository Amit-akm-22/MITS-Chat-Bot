---
type: PostgreSQL Table
title: kg_relationships
description: Directed, typed edges between knowledge-graph entities (source --[type]--> target).
resource: backend/app/models/database.py
tags: [postgres, knowledge-graph, relationships, edges]
timestamp: 2026-07-04T00:00:00Z
---

# kg_relationships

Directed edges of the knowledge graph: `source --[relationship_type]--> target`. Re-extracting an existing edge bumps `confidence`/`mention_count` rather than inserting a duplicate.

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `source_entity_id` | `VARCHAR(36)` FK, indexed | → [kg_entities](kg_entities.md).`id`, `ON DELETE CASCADE`. |
| `target_entity_id` | `VARCHAR(36)` FK, indexed | → [kg_entities](kg_entities.md).`id`, `ON DELETE CASCADE`. |
| `relationship_type` | `VARCHAR(50)` indexed | One of the closed set below. |
| `confidence` | `FLOAT` (default 0.5) | Extraction confidence. |
| `mention_count` | `INTEGER` (default 1) | Times this edge was observed. |
| `source_document` | `VARCHAR(36)` null | Provenance: originating document. |
| `source_chunk_id` | `VARCHAR(36)` null | Provenance: originating chunk. |
| `created_at` | `TIMESTAMPTZ` | `now()`. |

## Relationship types (closed set)

`teaches`, `offers`, `belongs_to`, `participated_in`, `related_to`, `organized`, `located_in`, `conducts_research_in`, `provides`, `mentions` (`RELATIONSHIP_TYPES`).

## Indexes

- **`ix_kg_rel_unique_edge`** — UNIQUE on `(source_entity_id, target_entity_id, relationship_type)`. Guarantees at most one edge of a given type between two nodes.
- B-tree on `source_entity_id`, `target_entity_id`, `relationship_type`.

## Role in retrieval

When `GRAPH_RETRIEVAL_ENABLED` is true, the graph retriever expands up to `GRAPH_MAX_HOPS = 2` from seed entities and synthesizes relationship chunks fed into RRF fusion as a third signal (`GRAPH_WEIGHT = 0.3`). See [Hybrid Retrieval](../runbooks/hybrid_retrieval.md).
