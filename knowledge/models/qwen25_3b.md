---
type: LLM Model
title: Qwen2.5 3B
description: Primary generator and query rewriter — handles ~80% of traffic at ~2–4s on CPU.
resource: https://ollama.com/library/qwen2.5
tags: [model, llm, ollama, qwen, primary]
timestamp: 2026-07-04T00:00:00Z
---

# Qwen2.5 3B

The default workhorse model. Fast enough for CPU-only inference to feel interactive, and capable enough for the majority of college queries.

- **Ollama tag:** `qwen2.5:3b` (config `OLLAMA_MODEL`).
- **Roles:** primary answer generation **and** [query rewriting/expansion](../runbooks/hybrid_retrieval.md) (vague queries like *"highest package?"* → *"What is the highest placement package at MITS Gwalior?"*).
- **Latency:** ~2–4 s per answer (CPU).
- **Coverage:** ~80% of routine queries.

## Escalation

Complex, multi-hop, or low-[confidence](../metrics/confidence.md) queries are escalated to [Qwen2.5 7B](qwen25_7b.md). The chosen model is recorded in [chat_history](../tables/chat_history.md).`model_used`.
