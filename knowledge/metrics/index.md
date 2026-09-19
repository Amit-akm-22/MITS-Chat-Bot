---
type: Section Index
title: Metrics
description: Scores the MITS platform computes, stores, and surfaces on the admin dashboard.
tags: [metrics, scoring, quality]
timestamp: 2026-07-04T00:00:00Z
---

# Metrics

Quantities the platform computes during retrieval and generation. Some are stored on rows (e.g. [trust_score](trust_score.md) on chunks, [confidence](confidence.md) on chats); others are derived on the admin dashboard.

| Metric | Range | Where it lives |
|---|---|---|
| [Trust Score](trust_score.md) | 0.0–1.0 | [document_chunks](../tables/document_chunks.md).`trust_score` |
| [Confidence](confidence.md) | 0.0–1.0 | [chat_history](../tables/chat_history.md).`confidence` |
| [Relevance Score](relevance_score.md) | 0.0–1.0 | [chat_history](../tables/chat_history.md).`relevance_score` |
| [Response Time](response_time_ms.md) | ms | [chat_history](../tables/chat_history.md).`response_time_ms` |
| [Hallucination Risk](hallucination_risk.md) | 0.0–1.0 (derived) | Admin dashboard (not persisted) |

Thresholds that gate behavior are defined in `backend/app/config.py`: `SIMILARITY_THRESHOLD = 0.35`, `CONFIDENCE_THRESHOLD = 0.5`.
