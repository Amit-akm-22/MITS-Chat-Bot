---
type: LLM Model
title: Qwen2.5 7B
description: Escalation generator for complex reasoning, and the offline knowledge-graph extraction model.
resource: https://ollama.com/library/qwen2.5
tags: [model, llm, ollama, qwen, escalation, graph-extraction]
timestamp: 2026-07-04T00:00:00Z
---

# Qwen2.5 7B

The stronger, slower model. Used only when the extra capability is worth the CPU cost.

- **Ollama tag:** `qwen2.5:7b` (config `OLLAMA_ESCALATION_MODEL` and `GRAPH_EXTRACTION_MODEL`).
- **Roles:**
  1. **Escalation generation** — triggered automatically for multi-hop or complex reasoning that the [3B model](qwen25_3b.md) is likely to get wrong.
  2. **Knowledge-graph extraction** — an offline/batch job that mines [kg_entities](../tables/kg_entities.md) and [kg_relationships](../tables/kg_relationships.md) from chunks (see [Graph Maintenance](../runbooks/graph_maintenance.md)). Batch context tolerates its slower speed.
- **Latency:** higher than 3B; reserved for cases that justify it.
