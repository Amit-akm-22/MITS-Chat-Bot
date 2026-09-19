---
type: Metric
title: Hallucination Risk
description: Derived dashboard indicator of how likely an answer strayed beyond its retrieved context.
tags: [metric, hallucination, quality, derived]
timestamp: 2026-07-04T00:00:00Z
---

# Hallucination Risk

A derived quality indicator surfaced on the admin dashboard, flagging answers likely to contain unsupported claims. It is **computed for display, not persisted** in a column of its own.

## Inputs

Combines the stored signals:

- Low [Confidence](confidence.md) (below `CONFIDENCE_THRESHOLD = 0.5`).
- Low [Relevance Score](relevance_score.md) — weak or empty retrieved context.
- Sparse `citations` on the [chat_history](../tables/chat_history.md) row.

## How to act on it

High hallucination risk is a curation signal: the underlying question lacks good coverage in the corpus. Close the gap by adding the verified answer to [Golden Knowledge](../datasets/golden_knowledge.md) or the [FAQ Seed](../datasets/faq_seed.md) — see the feedback loop in [chat_feedback](../tables/chat_feedback.md).

The RAG pipeline is evaluated offline for the same failure mode via the Ragas **Faithfulness** metric (`backend/scripts/evaluate.py`).
