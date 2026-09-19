---
type: PostgreSQL Table
title: chat_feedback
description: Detailed per-chat feedback — star rating, resolution, and failure category.
resource: backend/app/models/database.py
tags: [postgres, feedback, quality-loop]
timestamp: 2026-07-04T00:00:00Z
---

# chat_feedback

Structured feedback for continuous improvement. A low rating flags the conversation as a `LOW QUALITY RESPONSE` for admin review; the fix usually lands in [Golden Knowledge](../datasets/golden_knowledge.md) or the [FAQ Seed](../datasets/faq_seed.md).

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `chat_id` | `VARCHAR(36)` FK, UNIQUE | → [chat_history](chat_history.md).`id`, `ON DELETE CASCADE`. |
| `rating` | `INTEGER` | 1–5 stars. |
| `feedback_text` | `TEXT` null | Free-text comment. |
| `was_solved` | `BOOLEAN` null | Did the answer resolve the user's need? |
| `category` | `VARCHAR(50)` null | Failure category (e.g. *Wrong Information*, *Incomplete*). |
| `created_at` | `TIMESTAMPTZ` | `now()`. |

## Relationships

- **One-to-one → [chat_history](chat_history.md)** via the unique `chat_id`.

## Feedback loop

Ratings of 1–2 trigger a categorize prompt in the UI and a log flag. Admins review flagged chats daily and curate the correct answer into a higher-trust source — see [Ingest Golden Knowledge](../runbooks/ingest_golden_knowledge.md).
