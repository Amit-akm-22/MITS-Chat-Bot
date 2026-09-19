---
type: Metric
title: Trust Score
description: Per-chunk authority score (0.0–1.0) that boosts high-trust sources during RRF fusion.
resource: backend/app/services/pgvector_store.py
tags: [metric, trust, ranking, rrf]
timestamp: 2026-07-04T00:00:00Z
---

# Trust Score

How much the platform trusts a chunk based on **where it came from**. Stored as [document_chunks](../tables/document_chunks.md).`trust_score` and used to boost ranking so verified facts outrank crawled pages.

## Value by source

`trust_score` is set at **ingestion time**. Golden and uploaded lanes hardcode it; the web-crawl lane derives it per page from `page_classifier`.

| Source | `trust_score` | `source_type` | Assigned by |
|---|---|---|---|
| [Golden Knowledge](../datasets/golden_knowledge.md) | **1.0** | `golden_knowledge` | `ingest_markdown_file` (hardcoded) |
| [Uploaded Documents](../datasets/uploaded_documents.md) | 0.75 | `uploaded` | `ingest_document` (hardcoded) |
| [Web Crawl](../datasets/web_crawl.md) — official domain | 0.9 | `web_crawl` | `page_classifier` |
| [Web Crawl](../datasets/web_crawl.md) — notices/circulars | 0.95 | `web_crawl` | `page_classifier` |
| [Web Crawl](../datasets/web_crawl.md) — generic scraped | 0.7 | `web_crawl` | `page_classifier` |
| [Web Crawl](../datasets/web_crawl.md) — external ref | 0.4 | `web_crawl` | `page_classifier` |

> `0.5` is only the **column default/fallback** (`DocumentChunk.trust_score`, and the `.get(..., 0.5)` in the crawl path) — real crawled MITS pages score 0.7–0.95.

## RRF boost (`_trust_multiplier`)

During [hybrid retrieval](../runbooks/hybrid_retrieval.md), each chunk's RRF contribution is multiplied by:

| Condition | Multiplier |
|---|---|
| `trust ≥ 0.99` (golden) | **1.60** (+60%) |
| `trust ≥ 0.70` (uploaded, official/notice/scraped crawl) | 1.15 (+15%) |
| otherwise (external refs ≤ 0.4, graph) | 1.00 (no boost) |

Defined in `PgVectorStore._trust_multiplier` (`backend/app/services/pgvector_store.py`).

> **Consequence:** because official crawled pages (0.9) and notices (0.95) clear the `0.70` threshold, they receive the same +15% boost as uploaded docs — only golden knowledge (1.0) is uniquely privileged at +60%. If you want crawled content to *never* out-boost uploads, the classifier scale and the multiplier thresholds need to be reconciled.

## Why it matters

Trust is the mechanism that makes precedence work: a verified answer to *"Is MITS a Deemed University?"* beats a stale crawled page, even if the crawled page scores higher on raw similarity.
