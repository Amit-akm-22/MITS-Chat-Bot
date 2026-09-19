---
type: Change Log
title: Knowledge Bundle — Change Log
description: Chronological history of changes to the MITS AI Chatbot OKF bundle.
tags: [okf, changelog]
timestamp: 2026-07-04T00:00:00Z
---

# Change Log

Newest first. Each entry records what changed in the bundle and why.

## 2026-07-04 — Bug & inconsistency sweep across the ingestion + retrieval core

Fixed a batch of confirmed bugs and inconsistencies (code in `backend/`; documented here as they affect cataloged behavior):

- **Redis cache never verified connectivity** (`cache_service.get_redis`): `ping()` on the async client was not awaited (leaked coroutine, no real check). Now awaited.
- **Semantic/L1 cache key mismatch** (`rag_pipeline`): responses were written under the *expanded* query but read under the *original*, so vague/expanded queries never hit the cache. Now both use the original question.
- **`reindex_all()` (G3)**: rewritten to re-embed existing chunks in place instead of the broken file-path rebuild that corrupted trust scores.
- **Upload dedup (G5)**: `POST /api/documents/upload` now skips byte-identical re-uploads (content-hash check).
- **Crawl `source_type` inconsistency**: crawled `documents.metadata_json.source_type` was the classifier page-type (`website`/`notice`) while chunks used `web_crawl`. Now consistent (`web_crawl`), with the page type kept under `page_type`.
- **Dead/broken code removed**: `celery_app.process_document_task` called the retired `document_processor.py`, which imports a non-existent `generate_embeddings` — removed (it was never enqueued).
- **DRY**: consolidated the golden-seed CSV→markdown logic (previously duplicated in `main.py` startup, the reseed endpoint, and the seed script) into one shared `seed_golden_knowledge_from_files` helper.

Noted but intentionally not changed: the reranker's trust multiplier (1.50 for golden) differs from the RRF multiplier (1.60) — two separate pipeline stages; and the streaming `/chat/stream` endpoint does not use the semantic cache (a feature gap, not a bug).

## 2026-07-04 — Build full-ingestion orchestrator; fix crawl bug and coverage gaps

Code changes in `backend/` (documented here because they change how the cataloged lanes behave):

- **New** `backend/scripts/full_ingest.py` — idempotent one-command orchestrator running all phases with verification counts.
- **Fixed G10** in `ingestion_pipeline.py`: `crawl_and_ingest` used `text(...)` without importing it → every crawled page raised a swallowed `NameError`, so the web crawl ingested **nothing**. Added the import.
- **Fixed G1**: `ingest_pdf_url` / `ingest_pdf_urls` download + ingest crawled PDFs; `crawl_and_ingest` now returns `pdf_urls`.
- **Fixed G9**: `ingest_local_documents` sweeps `data/documents/` (dedup by content hash).
- `ingest_document` gained `trust_score` / `source_type` params (defaults unchanged).
- Updated [runbooks/full_ingestion.md](runbooks/full_ingestion.md) gap table and [datasets/web_crawl.md](datasets/web_crawl.md) accordingly.

## 2026-07-04 — Add Full Ingestion runbook; correct two lane inaccuracies

- Added [runbooks/full_ingestion.md](runbooks/full_ingestion.md) — end-to-end bootstrap plan, the shared pipeline stages, the four data lanes, and 5 coverage gaps (crawled PDFs uningested, `faq_entries` not auto-seeded, broken `reindex_all`, graph no-op without Celery, no golden/upload dedup).
- **Corrected** [datasets/faq_seed.md](datasets/faq_seed.md): `mits_faqs.csv` auto-seeds into **golden chunks**, not `faq_entries`; the short-circuit table is populated only via `/api/admin/faqs/bulk-csv`.
- **Corrected** [datasets/web_crawl.md](datasets/web_crawl.md) and [metrics/trust_score.md](metrics/trust_score.md): web-crawl trust is classifier-assigned (0.4–0.95), not a flat 0.5; official/notice pages clear the +15% RRF boost threshold. Crawler is httpx + Trafilatura (not Crawl4AI in the live path).

## 2026-07-04 — Bundle created (OKF v0.1)

Initial Open Knowledge Format bundle authored from the codebase:

- **datasets/** — 4 sources: [golden_knowledge](datasets/golden_knowledge.md), [faq_seed](datasets/faq_seed.md), [web_crawl](datasets/web_crawl.md), [uploaded_documents](datasets/uploaded_documents.md).
- **tables/** — 10 PostgreSQL + pgvector tables documented from `backend/app/models/database.py` and `backend/scripts/migrations/001_knowledge_graph.sql`.
- **metrics/** — 5 metrics: trust score, confidence, relevance score, response time, hallucination risk.
- **models/** — 4 local models: Qwen2.5 3B, Qwen2.5 7B, nomic-embed-text, ms-marco reranker.
- **runbooks/** — 3 procedures: golden-knowledge ingestion, graph maintenance, hybrid retrieval.

Schema and config values sourced from `backend/app/models/database.py`, `backend/app/services/pgvector_store.py`, and `backend/app/config.py` at commit `b791769`.
