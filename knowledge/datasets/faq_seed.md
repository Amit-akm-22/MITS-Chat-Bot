---
type: Dataset
title: FAQ Seed
description: Curated question/answer pairs that short-circuit the LLM for high-frequency queries.
resource: mits_faqs.csv
tags: [dataset, faq, short-circuit]
timestamp: 2026-07-04T00:00:00Z
---

# FAQ Seed

A CSV of high-frequency Q&A. Note the `mits_faqs.csv` file feeds **two different destinations** depending on the ingestion path — a subtlety worth knowing:

- **Origin:** `mits_faqs.csv` (template: `faq_template.csv`).
- **Columns:** `question`, `answer`, `category`, `priority`.

| Path | Destination | Effect |
|---|---|---|
| **Startup auto-seed** (`main.py`) / `seed_golden_knowledge.py` | Converted to markdown → embedded into [document_chunks](../tables/document_chunks.md) as **golden knowledge** (`source_type=golden_knowledge`, `category=faq`, trust 1.0) | The Q&A becomes retrievable RAG context. |
| **Admin import** `POST /api/admin/faqs/bulk-csv` | Rows inserted into the [faq_entries](../tables/faq_entries.md) table (`priority`, `is_active`) | Enables the **zero-latency short-circuit** — served before the RAG pipeline runs. |

> ⚠️ The two paths are independent. First boot populates *golden chunks* but **not** `faq_entries`; the short-circuit table stays empty until an admin imports the CSV (or adds rows in the **FAQ Manager**). See [Full Ingestion → Phase 3](../runbooks/full_ingestion.md).

## Why the short-circuit exists

Questions like *"How do I get an NOC?"* or *"What is the NAAC grade?"* are asked constantly and have a single correct answer. Serving them from [faq_entries](../tables/faq_entries.md) avoids CPU-bound generation and guarantees a consistent response — those rows are **not** embedded and are matched before retrieval/generation. (Intent classification itself is handled separately by the rule-based `intent_router`, which reads keywords, not this table.)

## Categories

`General`, `Contact`, `About`, `Academics`, `Administration`, `Student Life`, `Alumni`, `Admissions`, `Examinations`.
