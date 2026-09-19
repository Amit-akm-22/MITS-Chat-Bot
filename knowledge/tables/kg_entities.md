---
type: PostgreSQL Table
title: kg_entities
description: Canonical nodes in the knowledge graph — faculty, departments, courses, clubs, and more.
resource: backend/app/models/database.py
tags: [postgres, knowledge-graph, entities, pgvector, pg-trgm]
timestamp: 2026-07-04T00:00:00Z
---

# kg_entities

Deduplicated nodes of the knowledge graph. Each row is one real-world entity (a professor, a department, a course), collapsing every surface form seen during extraction into a single canonical node.

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `name` | `VARCHAR(500)` | First-seen surface form. |
| `type` | `VARCHAR(50)` indexed | One of the closed **entity types** below. |
| `canonical_name` | `VARCHAR(500)` indexed | Normalized, deduplicated display name. |
| `aliases` | `JSON` null | All surface forms that resolve to this node. |
| `metadata_json` | `JSON` null | Extra attributes. |
| `mention_count` | `INTEGER` (default 1) | Bumped each time the entity is re-seen. |
| `embedding` | `vector(768)` null | Embedding of `canonical_name` for semantic dedup. |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `now()` (updated on change). |

## Entity types (closed set)

`faculty`, `department`, `course`, `subject`, `event`, `club`, `lab`, `company`, `placement`, `notice`, `research_area`, `student_service`. Extraction output is validated against this set (`ENTITY_TYPES`).

## Indexes

- **`ix_kg_entities_canonical_type`** — UNIQUE on `(canonical_name, type)`. The same string can be both a `department` and a `course` without colliding; identical (name, type) dedupes.
- **`ix_kg_entities_name_trgm`** — GIN `gin_trgm_ops` on `canonical_name` for fuzzy matching (floor `GRAPH_ENTITY_FUZZY_THRESHOLD = 0.35`).

## Relationships

- **One-to-many → [kg_relationships](kg_relationships.md)** as both `source_entity_id` and `target_entity_id` (`ON DELETE CASCADE`).
- Extracted from [document_chunks](document_chunks.md) by the [graph maintenance](../runbooks/graph_maintenance.md) pipeline using [Qwen2.5 7B](../models/qwen25_7b.md).
