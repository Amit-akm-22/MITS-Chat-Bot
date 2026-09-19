---
type: Dataset
title: Web Crawl
description: Content scraped from the official MITS website; the broad background corpus, trust-scored per page.
resource: https://web.mitsgwalior.in/
tags: [dataset, web-crawl, trafilatura, trust-scored]
timestamp: 2026-07-04T00:00:00Z
---

# Web Crawl

The bulk background corpus, scraped from the official MITS website. It provides breadth (notices, department pages, schedules) and is trust-scored **per page** by the classifier, so official notices rank high while stray external references rank low.

- **Origin:** `SCRAPER_BASE_URL = https://web.mitsgwalior.in/` (config: `backend/app/config.py`).
- **Crawler:** `SmartCrawler` (`crawler_service.py`) — an httpx BFS over the domain; **Trafilatura** extracts main content and strips nav/footer/boilerplate. Limited to `SCRAPER_MAX_PAGES = 500`, `SCRAPER_DELAY = 1.0s`. (The module docstring mentions Crawl4AI, but the live path is httpx + Trafilatura.)
- **Chunking:** the project's own `semantic_chunk` (markdown-entity → section → recursive character split), not fixed windows.
- **Trust:** [`trust_score`](../metrics/trust_score.md) assigned by `page_classifier` — official domain **0.9**, notices **0.95**, generic scraped **0.7**, external **0.4**. `source_type = "web_crawl"`. The `0.5` seen elsewhere is only the column *default/fallback*, so official pages (≥0.7) **do** earn the +15% RRF boost.

## Storage & dedup

Each page becomes a [documents](../tables/documents.md) row (`source_url` set) whose chunks land in [document_chunks](../tables/document_chunks.md). Pages are **deduplicated by `content_hash`** (first 500 chars) — the only lane with built-in dedup. Chunks also feed the [knowledge-graph extractor](../runbooks/graph_maintenance.md).

## Linked PDFs

The crawler collects PDF links (`pdf_urls`) during the BFS. These are now downloaded and ingested (as trust-0.85 `uploaded` chunks) by `ingest_pdf_urls` when the [Full Ingestion](../runbooks/full_ingestion.md) orchestrator runs with `--crawl-pdfs`. Previously they were only counted (gap G1, now fixed).

## Freshness

Recrawl is triggered from the admin dashboard **Knowledge Manager** (`POST /api/admin/crawl`).
