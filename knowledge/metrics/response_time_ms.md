---
type: Metric
title: Response Time
description: End-to-end latency of a chat response in milliseconds.
resource: backend/app/models/database.py
tags: [metric, latency, performance]
timestamp: 2026-07-04T00:00:00Z
---

# Response Time

Wall-clock latency to produce an answer, in milliseconds. Stored as [chat_history](../tables/chat_history.md).`response_time_ms` and averaged on the admin dashboard.

## Typical ranges

| Path | Approx latency |
|---|---|
| [FAQ](../datasets/faq_seed.md) / [semantic_cache](../tables/semantic_cache.md) hit | near-zero (no generation) |
| [Qwen2.5 3B](../models/qwen25_3b.md) generation | ~2–4 s |
| [Qwen2.5 7B](../models/qwen25_7b.md) escalation | higher (larger model, CPU-only) |

## Notes

CPU-only inference makes latency the primary reason the platform prefers the 3B model and short-circuits with FAQ/cache wherever possible. When benchmarking generation speed, exclude cache/FAQ hits — they aren't representative.
