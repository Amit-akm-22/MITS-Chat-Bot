---
type: Runbook
title: Hybrid Retrieval
description: How semantic + keyword (+ graph) signals are fused with RRF and trust boosting, and how to tune it.
resource: backend/app/services/pgvector_store.py
tags: [runbook, retrieval, rrf, tuning]
timestamp: 2026-07-04T00:00:00Z
---

# Runbook: Hybrid Retrieval

How the platform turns a question into a ranked context set. Implemented in `PgVectorStore.hybrid_search` (`backend/app/services/pgvector_store.py`).

## The pipeline

1. **Safety filter** — block prompt injections / profanity.
2. **Query rewrite** — [Qwen2.5 3B](../models/qwen25_3b.md) expands vague queries.
3. **Three retrieval signals** over [document_chunks](../tables/document_chunks.md):
   - **Semantic** — pgvector cosine over the HNSW index; keeps hits ≥ `SIMILARITY_THRESHOLD = 0.35`.
   - **Keyword** — `ts_rank` over the tsvector GIN index (catches exact codes like `CS302`).
   - **Graph** (optional) — relationship chunks synthesized from [kg_relationships](../tables/kg_relationships.md) when `GRAPH_RETRIEVAL_ENABLED`.
4. **RRF fusion** — `score = Σ weight / (60 + rank + 1) × trust_multiplier`, deduped by chunk id.
5. **Trust boost** — golden ×1.60, uploaded ×1.15, else ×1.00 (see [Trust Score](../metrics/trust_score.md)).
6. **Rerank** — [ms-marco cross-encoder](../models/ms_marco_reranker.md) trims `RETRIEVAL_TOP_K = 20` → `RERANK_TOP_K = 8`.
7. **Generate** — context → Qwen, streamed via SSE.

## Fusion weights (`backend/app/config.py`)

| Path | Weights |
|---|---|
| Two-signal (no graph) | `semantic_weight = 0.7`, `keyword_weight = 0.3` |
| Three-signal (graph on) | `VECTOR_WEIGHT = 0.4`, `BM25_WEIGHT = 0.3`, `GRAPH_WEIGHT = 0.3` |

## Tuning guidance

- **Missing exact terms** (subject codes, portal names) → raise `BM25_WEIGHT`.
- **Paraphrased questions underperform** → raise `VECTOR_WEIGHT`.
- **Verified facts not winning** → confirm the source is [Golden Knowledge](../datasets/golden_knowledge.md) (trust 1.0); the ×1.60 boost only applies at `trust ≥ 0.99`.
- The three graph weights must be tuned **together** — graph is additive, not a replacement.
- Validate changes with Ragas **Context Precision** (`backend/scripts/evaluate.py`).
