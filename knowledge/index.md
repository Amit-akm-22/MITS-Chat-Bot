---
type: Knowledge Bundle
title: MITS AI Chatbot — Knowledge Bundle
description: Open Knowledge Format (OKF) v0.1 catalog of the datasets, tables, metrics, models, and runbooks behind the MITS RAG platform.
resource: https://github.com/AyanAhmedKhan/mits-chatbot
tags: [mits, rag, okf, catalog, pgvector]
timestamp: 2026-07-04T00:00:00Z
---

# MITS AI Chatbot — Knowledge Bundle

This directory is an **[Open Knowledge Format (OKF)](https://cloud.google.com/blog/products/data-analytics/introducing-the-open-knowledge-format) v0.1** bundle. It is the versioned, human- and agent-readable catalog of the data assets that power the **MITS AI Chatbot** — the CPU-only, locally-hosted RAG platform built for Madhav Institute of Technology & Science (MITS), Gwalior.

An OKF bundle is *just markdown, just files, just YAML frontmatter*. Every file below is a **concept** — a table, a dataset, a metric, a model, or a runbook — that both a human curator and the platform's own agents can read without a translation layer.

## Why this exists

The knowledge the chatbot needs (which table holds embeddings, what a trust score of `1.0` means, how RRF fuses three signals, where golden knowledge comes from) previously lived only in code comments, the `README.md`, and a few engineers' heads. This bundle formalizes that scattered context into a portable catalog that:

- **Lives in version control** alongside the code it describes.
- **Is producer/consumer independent** — hand-authored today, regenerable by an enrichment agent tomorrow, consumable by any viewer or agent.
- **Cross-links** concepts into a graph richer than the folder tree (e.g. a metric links to the table column that stores it).

## How to navigate

Start at a section index, then drill into concepts. Every folder has an `index.md` for progressive disclosure.

| Section | What it catalogs |
|---|---|
| [datasets/](datasets/index.md) | Knowledge sources ingested into the platform (golden knowledge, FAQ seed, web crawl, uploaded PDFs). |
| [tables/](tables/index.md) | Every PostgreSQL + pgvector table, with columns, indexes, and join paths. |
| [metrics/](metrics/index.md) | Scores the platform computes and stores (trust, confidence, relevance, latency, hallucination risk). |
| [models/](models/index.md) | Local Ollama models: generators, embedder, and reranker. |
| [runbooks/](runbooks/index.md) | Operational playbooks: ingestion, graph maintenance, hybrid retrieval. |

See [log.md](log.md) for the change history of this bundle.

## Conventions used in this bundle

This bundle follows OKF v0.1 conformance plus a small set of local conventions:

1. **One concept per file; the file path is the concept's identity.** `tables/document_chunks.md` *is* the `document_chunks` concept.
2. **Required frontmatter field: `type`.** Every concept also carries `title`, `description`, and `timestamp`; most carry `resource` and `tags`.
3. **Relative markdown links** (`./document_chunks.md`, `../datasets/golden_knowledge.md`) are used for cross-references so the bundle renders correctly on GitHub and moves between systems without rewriting paths.
4. **Reserved filenames:** `index.md` (section overview) and `log.md` (change history).

### Type vocabulary

OKF is minimally opinionated — producers define their own `type` values. This bundle uses:

| `type` | Meaning |
|---|---|
| `Knowledge Bundle` | The root of this OKF bundle (this file). |
| `Section Index` | A folder overview / progressive-disclosure node. |
| `Dataset` | A source of knowledge ingested into the platform. |
| `PostgreSQL Table` | A physical table in the `mits_chatbot` database. |
| `Metric` | A computed/stored score with a defined range and semantics. |
| `LLM Model` / `Embedding Model` / `Reranker Model` | A local Ollama or cross-encoder model. |
| `Runbook` | An operational procedure. |

## For agents consuming this bundle

- Read the relevant section `index.md` first, then only the concept files you need.
- Frontmatter `type`, `tags`, and `title` are the queryable surface; the markdown body is the detail.
- Column-level facts (schema, trust semantics, join keys) are authoritative here; if this bundle and a stale docstring disagree, prefer the source of truth named in each concept's `resource` field.
