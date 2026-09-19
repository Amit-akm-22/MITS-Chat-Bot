---
type: Dataset
title: Golden Knowledge
description: Manually verified, authoritative MITS facts. Highest trust; overrides all other sources.
resource: data/golden_knowledge.md
tags: [dataset, golden-knowledge, verified, trust-1.0]
timestamp: 2026-05-31T00:00:00Z
---

# Golden Knowledge

The curated, hand-verified knowledge base of MITS facts — accreditation, programs, admissions, exams, portals, contacts. It is the **source of truth**: when it disagrees with a crawled page, it wins.

- **Origin:** `data/golden_knowledge.md`, authored and reviewed by admins.
- **Ingestion:** Uploaded through the admin dashboard (see [Ingest Golden Knowledge](../runbooks/ingest_golden_knowledge.md)) or the `POST /api/admin/upload-knowledge` endpoint. Bypasses the web crawler entirely.
- **Trust:** [`trust_score`](../metrics/trust_score.md) = **1.0**, `source_type = "golden_knowledge"` on every resulting chunk.
- **Effect:** Trust-1.0 chunks receive a **+60% RRF boost** during [hybrid retrieval](../runbooks/hybrid_retrieval.md), so verified facts surface first.

## Coverage

About / accreditation (NAAC A++, Deemed University since March 2024), contact info, academic programs (B.Tech, M.Tech, MBA, Ph.D.), admissions & scholarships, examinations, student life, placements, portals, and notable alumni.

## Storage

Chunked and embedded into [document_chunks](../tables/document_chunks.md) with a parent row in [documents](../tables/documents.md) (`category` set per section). Embeddings come from [nomic-embed-text](../models/nomic_embed_text.md).

## Curation

Owned by MITS admins. When a low-rated chat ([chat_feedback](../tables/chat_feedback.md)) reveals a wrong or missing fact, the fix belongs here — re-upload the corrected `.md`. Keep the `_Last Updated_` line current.
