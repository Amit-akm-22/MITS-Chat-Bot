---
type: PostgreSQL Table
title: faq_entries
description: Curated Q&A that short-circuits the LLM for high-frequency questions.
resource: backend/app/models/database.py
tags: [postgres, faq, short-circuit]
timestamp: 2026-07-04T00:00:00Z
---

# faq_entries

Admin-curated question/answer pairs served directly by the rule-based router, bypassing retrieval and generation entirely. Seeded from the [FAQ Seed](../datasets/faq_seed.md) CSV and managed in the dashboard's FAQ Manager.

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `question` | `TEXT` | Trigger question. |
| `answer` | `TEXT` | Canonical answer returned verbatim. |
| `category` | `VARCHAR(100)` null, indexed | e.g. `Admissions`, `Examinations`. |
| `priority` | `INTEGER` (default 0) | Higher wins when multiple entries match. |
| `is_active` | `BOOLEAN` (default true) | Disable without deleting. |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `now()` (updated on change). |

## Why it's separate from the corpus

Unlike [document_chunks](document_chunks.md), FAQ rows are **not embedded** and never enter RRF. They resolve *before* the RAG pipeline, giving zero-latency, deterministic answers to the most common queries (NOC, NAAC grade, contact info).
