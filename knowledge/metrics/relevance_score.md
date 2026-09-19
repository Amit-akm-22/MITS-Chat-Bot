---
type: Metric
title: Relevance Score
description: How well retrieved context matched the query, from the cross-encoder reranker.
resource: backend/app/config.py
tags: [metric, relevance, reranking, retrieval]
timestamp: 2026-07-04T00:00:00Z
---

# Relevance Score

A measure of retrieval quality — how relevant the context fed to the generator was to the user's question. Stored as [chat_history](../tables/chat_history.md).`relevance_score`.

## Where it comes from

The [ms-marco cross-encoder reranker](../models/ms_marco_reranker.md) scores each of the `RETRIEVAL_TOP_K = 20` fused candidates against the query, and the top `RERANK_TOP_K = 8` are kept as context. The reranker's scores are the basis of this metric.

## Related config

- `SIMILARITY_THRESHOLD = 0.35` — floor below which a semantic hit is discarded before reranking.
- Low relevance is an early signal of a knowledge gap: if nothing relevant is retrieved, the answer is likely to be low [confidence](confidence.md) and high [hallucination risk](hallucination_risk.md).
