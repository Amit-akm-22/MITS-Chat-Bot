---
type: Dataset
title: Uploaded Documents
description: Admin-uploaded PDFs/DOCX (e.g. hostel rules, papers) ingested into the corpus.
resource: data/documents/
tags: [dataset, uploads, pdf, trust-0.75]
timestamp: 2026-07-04T00:00:00Z
---

# Uploaded Documents

Files admins upload directly through the dashboard — official PDFs and documents that are more authoritative than a crawled page but not hand-verified line-by-line.

- **Origin:** `UPLOAD_DIR = data/documents/`. Allowed types: `.pdf, .docx, .txt, .md, .html, .png, .jpg, .jpeg` (`MAX_UPLOAD_SIZE_MB = 50`).
- **Examples on disk:** `Rules_Regulations_for_Hostel_Residents.pdf`, `Federated_Learning_for_Privacy-Preserving_DDoS_Detection...pdf`.
- **Processing:** PDF text extraction → semantic chunking → embedding via [nomic-embed-text](../models/nomic_embed_text.md).
- **Trust:** [`trust_score`](../metrics/trust_score.md) = **0.75**, `source_type = "uploaded"`. Receives a **+15% RRF boost**.

## Storage

Parent row in [documents](../tables/documents.md) (`file_type`, `file_size`, `status`); chunks in [document_chunks](../tables/document_chunks.md). Files are stored with a UUID-prefixed filename to avoid collisions.

## Note

A `.md` uploaded through the **golden** path is treated as [Golden Knowledge](golden_knowledge.md) (trust 1.0), not as a trust-0.75 upload — the distinction is the upload channel, not the file extension.
