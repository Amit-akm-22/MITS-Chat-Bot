---
type: Runbook
title: Graph Maintenance
description: Scheduled knowledge-graph extraction and cleanup, via cron or Celery beat.
resource: backend/scripts/run_maintenance.py
tags: [runbook, knowledge-graph, cron, celery]
timestamp: 2026-07-04T00:00:00Z
---

# Runbook: Graph Maintenance

Keeps the knowledge graph ([kg_entities](../tables/kg_entities.md), [kg_relationships](../tables/kg_relationships.md)) fresh and clean. Extraction reads new [document_chunks](../tables/document_chunks.md), mines entities/edges with [Qwen2.5 7B](../models/qwen25_7b.md), and records each chunk in [kg_extraction_log](../tables/kg_extraction_log.md) for idempotency.

## Schedule it — pick ONE

Run **either** OS cron **or** Celery beat, never both.

**OS cron** (`deployment/cron/mits-graph-maintenance.cron`) — nightly 02:30:
```
30 2 * * * mits cd /opt/mits-chatbot/backend && /opt/mits-chatbot/venv/bin/python -m scripts.run_maintenance >> /var/log/mits-graph-maint.log 2>&1
```

**Celery beat** — `deployment/systemd/mits-celery-beat.service`.

## Run on demand

From `backend/` with the venv active:
```
python -m scripts.run_maintenance                  # safe sweep, no deletions
python -m scripts.run_maintenance --delete-orphans # also delete single-mention orphan entities
```
Prints a JSON report.

## Config knobs (`backend/app/config.py`)

- `GRAPH_EXTRACTION_ENABLED` — extract entities during ingestion.
- `GRAPH_EXTRACTION_MODEL = qwen2.5:7b` — batch job → stronger model is affordable.
- `GRAPH_MAX_HOPS = 2`, `GRAPH_MAX_ENTITIES_PER_QUERY = 8`, `GRAPH_ENTITY_FUZZY_THRESHOLD = 0.35`.

## Safety

Default sweep never deletes. Only add `--delete-orphans` once you've confirmed single-mention entities are genuine noise — deletions cascade to their [relationships](../tables/kg_relationships.md).
