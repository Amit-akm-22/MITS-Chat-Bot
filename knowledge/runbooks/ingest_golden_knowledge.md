---
type: Runbook
title: Ingest Golden Knowledge
description: How to add verified, trust-1.0 facts through the admin dashboard.
resource: backend/app/api/admin.py
tags: [runbook, ingestion, golden-knowledge, admin]
timestamp: 2026-07-04T00:00:00Z
---

# Runbook: Ingest Golden Knowledge

Use this to add or correct **authoritative** MITS facts. Golden knowledge is trust-`1.0` and outranks everything else in retrieval.

## When to run

- A [chat_feedback](../tables/chat_feedback.md) low rating exposed a wrong or missing fact.
- An official policy/date/contact changed.
- You want a fact answered exactly, every time, over anything the [crawler](../datasets/web_crawl.md) might find.

## Steps

1. Edit `data/golden_knowledge.md` (or a focused `.md`). Keep the `_Last Updated_` line current. Use clear `**Q:** / A:` structure — it chunks cleanly.
2. Open the admin dashboard → **Knowledge Manager**.
3. Upload the `.md` through the **golden** upload path (or `POST /api/admin/upload-knowledge` with an admin JWT).
4. The pipeline chunks → embeds ([nomic-embed-text](../models/nomic_embed_text.md)) → writes to [document_chunks](../tables/document_chunks.md) with `trust_score = 1.0`, `source_type = "golden_knowledge"`.
5. Spot-check by asking the chatbot the exact question; confirm the verified answer wins and is cited.

## Result

New chunks receive the **+60% RRF boost** ([Trust Score](../metrics/trust_score.md)), so the verified fact surfaces first in [hybrid retrieval](hybrid_retrieval.md).

## Gotchas

- Uploading a `.md` through the *ordinary* document path makes it a trust-`0.75` [upload](../datasets/uploaded_documents.md), **not** golden. The channel sets the trust, not the extension.
- For a truly high-frequency question, also add a row to [faq_entries](../tables/faq_entries.md) to skip generation entirely.
