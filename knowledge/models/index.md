---
type: Section Index
title: Models
description: Local models served by Ollama (and one cross-encoder) that power generation, embedding, and reranking.
resource: backend/app/config.py
tags: [models, ollama, llm, embeddings]
timestamp: 2026-07-04T00:00:00Z
---

# Models

Every model runs **locally** — CPU-only, zero external API cost. Generators and the embedder are served by [Ollama](https://ollama.com); the reranker is a sentence-transformers cross-encoder.

| Model | Role | Served by |
|---|---|---|
| [Qwen2.5 3B](qwen25_3b.md) | Primary generator + query rewriter (~80% of traffic) | Ollama |
| [Qwen2.5 7B](qwen25_7b.md) | Escalation generator + offline graph extraction | Ollama |
| [nomic-embed-text](nomic_embed_text.md) | 768-dim embeddings for chunks, cache, entities | Ollama |
| [ms-marco reranker](ms_marco_reranker.md) | Cross-encoder rerank of top-20 → top-8 | sentence-transformers |

Model selection and thresholds are configured in `backend/app/config.py` (`OLLAMA_MODEL`, `OLLAMA_ESCALATION_MODEL`, `EMBEDDING_MODEL`, `GRAPH_EXTRACTION_MODEL`).
