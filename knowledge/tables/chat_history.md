---
type: PostgreSQL Table
title: chat_history
description: One row per Q&A interaction — question, answer, intent, model, and quality scores.
resource: backend/app/models/database.py
tags: [postgres, chat, analytics, quality]
timestamp: 2026-07-04T00:00:00Z
---

# chat_history

The interaction log: every question the chatbot answered and how. Powers the admin "Recent Conversations" table and feeds the feedback loop.

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `session_id` | `VARCHAR(36)` indexed | Groups turns in a conversation. |
| `question` | `TEXT` | User query. |
| `answer` | `TEXT` | Generated / FAQ answer. |
| `intent` | `VARCHAR(50)` null, indexed | Router-classified intent. |
| `model_used` | `VARCHAR(50)` null | e.g. `qwen2.5:3b` or `qwen2.5:7b`. |
| `confidence` | `FLOAT` null | See [Confidence](../metrics/confidence.md). |
| `citations` | `JSON` null | Source chunks cited in the answer. |
| `relevance_score` | `FLOAT` null | See [Relevance Score](../metrics/relevance_score.md). |
| `response_time_ms` | `INTEGER` null | See [Response Time](../metrics/response_time_ms.md). |
| `was_helpful` | `BOOLEAN` null | Quick thumbs up/down. |
| `created_at` | `TIMESTAMPTZ` | `now()`. |

## Relationships

- **One-to-one → [chat_feedback](chat_feedback.md)** on `chat_history.id = chat_feedback.chat_id` (`ON DELETE CASCADE`). Detailed star ratings live there; `was_helpful` here is the lightweight signal.
- `model_used` references a [model](../models/index.md); `citations` reference [document_chunks](document_chunks.md) ids.
