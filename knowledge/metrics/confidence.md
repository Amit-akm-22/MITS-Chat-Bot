---
type: Metric
title: Confidence
description: Model self-reported confidence (0.0–1.0) in an answer; below threshold triggers a disclaimer.
resource: backend/app/config.py
tags: [metric, confidence, generation, guardrail]
timestamp: 2026-07-04T00:00:00Z
---

# Confidence

How sure the pipeline is about a generated answer. Stored as [chat_history](../tables/chat_history.md).`confidence`.

## Threshold

`CONFIDENCE_THRESHOLD = 0.5` (`backend/app/config.py`). When confidence falls **below** this, the UI appends a disclaimer signalling the answer may be incomplete or uncertain, rather than presenting it as authoritative.

## Relationship to other signals

- Distinct from [Trust Score](trust_score.md) (a property of *sources*) and [Relevance Score](relevance_score.md) (retrieval quality). Confidence is about the *generated answer* as a whole.
- Surfaced per-row in the admin "Recent Conversations" table and aggregated into the dashboard's quality view.
