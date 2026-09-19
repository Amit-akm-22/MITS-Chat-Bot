---
type: Runbook
title: Full Ingestion
description: End-to-end plan to populate an empty MITS chatbot from zero — how data flows in, the ordered procedure, and the coverage gaps to close.
resource: backend/app/services/ingestion_pipeline.py
tags: [runbook, ingestion, bootstrap, pipeline, orchestration]
timestamp: 2026-07-04T00:00:00Z
---

# Runbook: Full Ingestion

How to take a fresh database to a fully-populated knowledge base, and how each data lane is ingested. Read [Hybrid Retrieval](hybrid_retrieval.md) for what happens to this data at query time.

## How ingestion works (the shared pipeline)

Every lane funnels through the same stages in `backend/app/services/ingestion_pipeline.py`:

```
Source → Extract → Classify → Chunk → Embed → Store (document_chunks) → [async] Graph extract
```

- **Extract** — text out of PDF/DOCX/TXT/HTML/MD (`pdf_service.extract_text`, PyMuPDF + OCR fallback). Crawled pages are extracted by Trafilatura inside the crawler.
- **Classify** — `page_classifier.classify_page` assigns `category`, `department`, `trust_score`, `source_type` from URL patterns + content keywords. Curated markdown **skips** this step.
- **Chunk** — `chunking_service.semantic_chunk` picks a strategy by structure: `###` entity-atomic (faculty profiles) → `##` section-aware → recursive character split. `CHUNK_SIZE=1024`, `CHUNK_OVERLAP=128`, min 50 chars.
- **Embed** — `embeddings.generate_embeddings_batch` calls Ollama [nomic-embed-text](../models/nomic_embed_text.md) **sequentially** (one HTTP call per chunk — CPU-safe but the slowest stage). A failed embed inserts a **zero vector** to keep alignment (silent quality loss — watch the logs).
- **Store** — `PgVectorStore.add_chunks` bulk-inserts into [document_chunks](../tables/document_chunks.md) with a parent [documents](../tables/documents.md) row.
- **Graph extract** — `enqueue_graph_extraction(doc_id)` fires a Celery task ([Qwen2.5 7B](../models/qwen25_7b.md)) that fills [kg_entities](../tables/kg_entities.md) / [kg_relationships](../tables/kg_relationships.md). **No broker/worker → this is a silent no-op** (chunks are stored, graph stays empty). Backfill later with `scripts/build_graph.py`.

### The four data lanes (and their trust)

| Lane | Entry point | `source_type` | `trust_score` | Dedup? |
|---|---|---|---|---|
| **Golden knowledge** | startup auto-seed / `seed_golden_knowledge.py` / `POST /api/admin/upload-knowledge` | `golden_knowledge` | **1.0** (hardcoded) | ❌ none (re-run duplicates) |
| **Uploaded documents** | `POST /api/documents/upload` | `uploaded` | **0.75** (hardcoded) | ❌ none |
| **Web crawl** | `POST /api/admin/crawl` | `web_crawl` | **0.4–0.95** (classifier: official 0.9, notice 0.95, scraped 0.7, external 0.4) | ✅ by `content_hash` |
| **FAQ short-circuit** | `POST /api/admin/faqs/bulk-csv` | — (separate [faq_entries](../tables/faq_entries.md) table) | n/a | ❌ none |

> **Trust nuance:** the "web_crawl = 0.5" often quoted is only the column *default/fallback*. Real crawled MITS pages get **0.9–0.95** from the classifier, so official notices actually earn the **+15% RRF boost** (`trust ≥ 0.70`). Only golden knowledge (1.0) earns **+60%**. See [Trust Score](../metrics/trust_score.md).

## The one-command orchestrator

`backend/scripts/full_ingest.py` runs every phase below in order, idempotently, and prints verification counts. It closes G1 (crawled PDFs) and G9 (local sweep) inline.

```bash
cd backend
python -m scripts.full_ingest                       # local lanes + graph (no network crawl)
python -m scripts.full_ingest --crawl --crawl-pdfs   # full: also crawl + ingest crawled PDFs
python -m scripts.full_ingest --crawl --max-pages 100 --skip-graph
```

Flags: `--crawl`, `--crawl-pdfs`, `--max-pages N`, `--max-pdfs N`, `--skip-graph`, `--delete-orphans`. The manual phases below are what it automates (and what to run if you need one lane at a time).

## The full-ingestion procedure (manual, phase by phase)

Run the phases in order. Golden auto-seeds on first app boot, so in practice you drive phases 3–7.

### Phase 0 — Preconditions

- **Ollama** up with all three models pulled: `qwen2.5:3b`, `qwen2.5:7b`, `nomic-embed-text`.
- **PostgreSQL** (pgvector) reachable at `DATABASE_URL`; `vector` + `pg_trgm` extensions (created by `init_db`).
- **Redis** up (Celery broker + cache).
- **Celery worker** running if you want the graph built inline — otherwise plan on Phase 6.
- `.env` set (`SCRAPER_BASE_URL`, admin creds, etc.).

### Phase 1 — Schema

Created automatically by `init_db()` on app startup (`Base.metadata.create_all` + extensions + the `trust_score`/`source_type` column-migration guard in `main.py`). DBA alternative: `psql -f backend/scripts/migrations/001_knowledge_graph.sql`.

### Phase 2 — Golden knowledge (trust 1.0)

**Automatic** on first startup — `main.py` seeds from `mits_faqs.csv` **and** `data/golden_knowledge.md` when zero golden chunks exist (idempotent guard). Manual equivalents:

```bash
cd backend && python -m scripts.seed_golden_knowledge   # standalone (no dedup — run once)
# or force a clean refresh from source files:
curl -X POST /api/admin/reseed-golden -H "Authorization: Bearer <admin-jwt>"
```

### Phase 3 — FAQ short-circuit table  ⚠️ not automatic

The startup seed puts `mits_faqs.csv` into **golden chunks**, *not* into [faq_entries](../tables/faq_entries.md). The zero-latency FAQ path needs the table populated explicitly:

```bash
curl -X POST /api/admin/faqs/bulk-csv \
  -H "Authorization: Bearer <admin-jwt>" \
  -F "file=@mits_faqs.csv"
```

### Phase 4 — Uploaded documents (trust 0.75)

For every file already sitting in `data/documents/` (and any new ones), POST it:

```bash
curl -X POST /api/documents/upload \
  -F "file=@data/documents/Rules_Regulations_for_Hostel_Residents.pdf" \
  -F "category=hostel"
```

Or sweep the whole directory at once (`ingest_local_documents`, dedup by content hash) — the orchestrator does this automatically:

```bash
cd backend && python -m scripts.full_ingest   # phase 4 sweeps data/documents/
```

### Phase 5 — Web crawl (trust 0.4–0.95)

```bash
curl -X POST "/api/admin/crawl?max_pages=500" -H "Authorization: Bearer <admin-jwt>"
```

BFS from `SCRAPER_BASE_URL`, ≤ `SCRAPER_MAX_PAGES` (500), `SCRAPER_DELAY=1.0s` between requests. Pages dedup by `content_hash`. **Linked PDFs** discovered during the crawl are now downloaded and ingested when you pass `--crawl-pdfs` (or call `ingest_pdf_urls`) — previously they were only counted.

### Phase 6 — Build the knowledge graph

If a Celery worker ran during phases 2/4/5, extraction already happened. Otherwise backfill (idempotent via [kg_extraction_log](../tables/kg_extraction_log.md)):

```bash
cd backend && python -m scripts.build_graph          # all docs, skip done chunks
#            python -m scripts.build_graph --force   # re-extract everything
```

### Phase 7 — Maintenance

```bash
cd backend && python -m scripts.run_maintenance                  # safe: dedup, embeddings, no deletes
#            python -m scripts.run_maintenance --delete-orphans   # also drop single-mention orphans
```
Or let Celery beat / the [graph-maintenance cron](graph_maintenance.md) run it nightly at 02:30.

### Phase 8 — Verify

```sql
SELECT source_type, COUNT(*) FROM document_chunks GROUP BY source_type;   -- corpus by lane
SELECT COUNT(*) FROM documents;
SELECT COUNT(*) FROM faq_entries WHERE is_active;                          -- Phase 3 worked?
SELECT COUNT(*) FROM kg_entities;  SELECT COUNT(*) FROM kg_relationships;  -- Phase 6 worked?
SELECT COUNT(*) FROM document_chunks WHERE embedding IS NULL;             -- failed embeds (should be 0)
```
Then run the RAG quality gate: `cd backend && python scripts/evaluate.py` (Ragas faithfulness / relevancy / context precision).

## Gaps — status

| # | Gap | Status |
|---|---|---|
| **G1** | **Crawled PDFs never ingested** — `SmartCrawler` collected `pdf_urls` but `crawl_and_ingest` only counted them. | ✅ **Fixed** — `ingest_pdf_urls` downloads + ingests them; `crawl_and_ingest` now returns `pdf_urls`; orchestrator `--crawl-pdfs`. |
| **G9** | **Local `data/documents/` files never auto-ingested** — only API-uploaded files were processed. | ✅ **Fixed** — `ingest_local_documents` sweeps the directory (dedup by content hash); orchestrator Phase 4. |
| **G10** | **Web crawl ingested nothing** — `crawl_and_ingest` used `text(...)` in its dedup check but never imported `text`, so every page raised `NameError` (swallowed per-page). | ✅ **Fixed** — `text` now imported. |
| **G2** | **`faq_entries` not auto-seeded** — CSV goes to golden chunks, not the short-circuit table. | ⚠️ By design. Orchestrator Phase 3 seeds it (dedup by question); or `/api/admin/faqs/bulk-csv`. |
| **G3** | **`reindex_all()` was broken** — built paths from `doc.filename` (uploads are `{uuid}{ext}`) and re-ingested every doc as trust-0.75 `uploaded`, corrupting trust. | ✅ **Fixed** — rewritten to re-embed existing chunks *in place* (recompute vectors from stored `chunk_text`), preserving text/trust/source_type. |
| **G4** | **Graph is a no-op without Celery.** | ⚠️ Mitigated. Orchestrator Phase 7 builds the graph inline (no broker needed); or `build_graph.py`. |
| **G5** | **No dedup on golden/uploaded** lanes. | ✅ **Fixed** — the upload endpoint now dedups by content hash; golden seeding is idempotent (shared helper); local sweep + crawled PDFs dedup. |

## Clean-slate re-ingest

When you need to rebuild from scratch (fixes G5 duplicates):

```sql
TRUNCATE document_chunks, documents, kg_relationships, kg_entities, kg_extraction_log RESTART IDENTITY CASCADE;
-- keep faq_entries unless you also re-import them
```
Then restart the app (auto-seeds golden) and re-run phases 3–7.

## Orchestrator internals

`backend/scripts/full_ingest.py` (built) chains the phases: seed golden (if empty) → import `faq_entries` (dedup by question) → **sweep `data/documents/`** (G9) → crawl (`--crawl`) → **download & ingest crawled PDFs** (`--crawl-pdfs`, G1) → build graph (unless `--skip-graph`) → maintenance → verification counts. It reuses these building blocks in `ingestion_pipeline.py`:

- `ingest_local_documents(db, directory=None)` — directory sweep, dedup by content hash.
- `ingest_pdf_url` / `ingest_pdf_urls(db, urls, …)` — download + ingest PDFs, dedup by `source_url`.
- `ingest_document(…, trust_score=0.75, source_type="uploaded")` — now accepts trust/source overrides so crawled PDFs can be tagged (default 0.85).
- `seed_golden_knowledge_from_files(db, *, force=False)` — the single golden-seed implementation shared by app startup, the reseed endpoint, the seed script, and this orchestrator.

All ingestion-lane gaps G1–G10 are now addressed. Broader (non-ingestion) bug fixes shipped in the same pass are recorded in [log.md](../log.md).

## Runtime expectations

Embedding is sequential over Ollama on CPU — the dominant cost. A 500-page crawl at ~5–15 chunks/page is thousands of one-at-a-time embedding calls; budget accordingly and run crawl/graph as background jobs (they already are). Graph extraction with the 7B model is the second-heaviest step.
