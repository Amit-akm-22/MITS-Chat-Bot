---
type: Section Index
title: Datasets
description: Knowledge sources ingested into the MITS RAG platform, ordered by trust.
tags: [datasets, ingestion, trust-score]
timestamp: 2026-07-04T00:00:00Z
---

# Datasets

Every piece of knowledge the chatbot retrieves originates from one of these sources. Each source is assigned a [trust score](../metrics/trust_score.md) that boosts or de-prioritizes its chunks during [hybrid retrieval](../runbooks/hybrid_retrieval.md). All sources are chunked, embedded, and stored as rows in [document_chunks](../tables/document_chunks.md).

| Dataset | Trust | `source_type` | Origin |
|---|---|---|---|
| [Golden Knowledge](golden_knowledge.md) | **1.0** (verified) | `golden_knowledge` | Manually curated `.md`, admin-uploaded. |
| [Uploaded Documents](uploaded_documents.md) | 0.75 | `uploaded` | Admin PDF/DOCX uploads. |
| [FAQ Seed](faq_seed.md) | n/a (bypasses RAG) | — | `mits_faqs.csv` → [faq_entries](../tables/faq_entries.md). |
| [Web Crawl](web_crawl.md) | 0.5 (default) | `web_crawl` | Crawl of `web.mitsgwalior.in`. |

**Precedence:** where two sources disagree, higher trust wins. Golden Knowledge is authoritative; a 2022 crawled page never overrides a verified fact.
