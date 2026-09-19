---
type: PostgreSQL Table
title: documents
description: One row per ingested file or crawled page — metadata, source, and indexing status.
resource: backend/app/models/database.py
tags: [postgres, ingestion, metadata]
timestamp: 2026-07-04T00:00:00Z
---

# documents

Parent record for every ingested unit of content. Its chunks live in [document_chunks](document_chunks.md).

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4, generated app-side. |
| `filename` | `VARCHAR(500)` | Original file name or page title. |
| `file_type` | `VARCHAR(20)` | `pdf`, `docx`, `md`, `html`, … |
| `file_size` | `INTEGER` | Bytes. |
| `chunk_count` | `INTEGER` | Number of child chunks (default 0). |
| `category` | `VARCHAR(100)` null | Topical category (e.g. `Examinations`). |
| `source_url` | `VARCHAR(1000)` null | Origin URL for [web-crawled](../datasets/web_crawl.md) pages. |
| `status` | `VARCHAR(20)` | `processing` → `indexed` → `failed`. |
| `metadata_json` | `JSON` null | Arbitrary source metadata. |
| `uploaded_at` | `TIMESTAMPTZ` | Server-defaulted `now()`. |
| `indexed_at` | `TIMESTAMPTZ` null | Set when indexing completes. |

## Relationships

- **One-to-many → [document_chunks](document_chunks.md)** on `documents.id = document_chunks.document_id` (`ON DELETE CASCADE`). Deleting a document removes all its chunks.

## Populated by

The ingestion pipeline for [Uploaded Documents](../datasets/uploaded_documents.md), [Web Crawl](../datasets/web_crawl.md), and [Golden Knowledge](../datasets/golden_knowledge.md).
