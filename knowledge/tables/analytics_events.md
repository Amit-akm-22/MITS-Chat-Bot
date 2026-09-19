---
type: PostgreSQL Table
title: analytics_events
description: Generic append-only telemetry stream for usage and system events.
resource: backend/app/models/database.py
tags: [postgres, analytics, telemetry]
timestamp: 2026-07-04T00:00:00Z
---

# analytics_events

Flexible, append-only event log for usage metrics and system telemetry that don't warrant a dedicated table. The `event_type` + `event_data` shape keeps it extensible without migrations.

## Schema

| Column | Type | Description |
|---|---|---|
| `id` | `VARCHAR(36)` PK | UUID4. |
| `event_type` | `VARCHAR(50)` indexed | Event name (e.g. `query`, `cache_hit`, `escalation`). |
| `event_data` | `JSON` null | Event-specific payload. |
| `session_id` | `VARCHAR(36)` null | Correlates to a chat session. |
| `created_at` | `TIMESTAMPTZ` | `now()`. |

## Notes

- Aggregated into the admin dashboard's Analytics panel alongside metrics derived from [chat_history](chat_history.md).
- Deeper LLM tracing (latency, cost) is handled separately by Langfuse when `LANGFUSE_ENABLED` is true.
