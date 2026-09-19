---
type: Reranker Model
title: ms-marco reranker
description: Cross-encoder that reranks the top-20 fused candidates down to the top-8 context chunks.
resource: https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2
tags: [model, reranker, cross-encoder, retrieval]
timestamp: 2026-07-04T00:00:00Z
---

# ms-marco reranker

A cross-encoder that re-scores retrieved candidates by reading the query and each chunk **together**, catching relevance that bi-encoder embeddings miss.

- **Model:** `cross-encoder/ms-marco-MiniLM-L-6-v2` (sentence-transformers).
- **Position in the pipeline:** runs after [hybrid retrieval](../runbooks/hybrid_retrieval.md) fuses signals into `RETRIEVAL_TOP_K = 20` candidates, and keeps the `RERANK_TOP_K = 8` best as generation context.
- **Output:** scores that back the [Relevance Score](../metrics/relevance_score.md) metric.

## Why rerank at all

Embedding search is fast but approximate; the cross-encoder is slower but far more precise per-pair. Retrieving broad (20) then reranking tight (8) balances recall against the limited context budget of the CPU-bound generators.
