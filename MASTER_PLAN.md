# MITS AI Chatbot — Master Implementation Plan v3

> **One file. Every decision. Every file. Every phase.**

---

## Final Architecture

```
Next.js Frontend (MITS Copilot UI)
       ↓
Nginx / Caddy
       ↓
FastAPI Backend
       ↓
LangGraph Orchestrator
       ↓
Rule-Based Router (zero-latency keyword/regex)
       ↓
Query Rewriter (Qwen 3B)
       ↓
Hybrid Retrieval (PostgreSQL BM25 + pgvector)
       ↓
Reranker (ms-marco cross-encoder)
       ↓
Qwen2.5:3b (simple) / Qwen2.5:7b (complex)
       ↓
Hallucination Guard + Structured JSON Output
       ↓
Redis Cache + Session Memory
       ↓
Langfuse Observability
```

### Data Ingestion Pipeline
```
Crawl4AI (JS-rendered smart crawl)
       ↓
Trafilatura (boilerplate removal)
       ↓
Page Classifier (category + trust score)
       ↓
PyMuPDF + OCR (PDF extraction)
       ↓
LlamaIndex SemanticChunker
       ↓
Metadata Enricher (URL, date, dept, trust)
       ↓
nomic-embed-text (Ollama embeddings)
       ↓
pgvector + PostgreSQL (hybrid storage)
       ↓
Dedup + Celery Beat refresh
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js + Tailwind |
| Backend | FastAPI + Uvicorn |
| Orchestration | LangGraph |
| Primary LLM | Qwen2.5:3b (via Ollama) |
| Escalation LLM | Qwen2.5:7b (via Ollama) |
| Embeddings | nomic-embed-text (Ollama, 768d) |
| Vector DB | PostgreSQL + pgvector (HNSW) |
| Keyword Search | PostgreSQL tsvector + pg_trgm |
| Reranker | cross-encoder/ms-marco-MiniLM-L-6-v2 |
| Crawler | Crawl4AI + Trafilatura |
| PDF | PyMuPDF + pytesseract |
| Chunker | LlamaIndex SemanticChunker |
| Cache | Redis (semantic cache + session memory) |
| Queue | Celery + Redis |
| Database | PostgreSQL 16 |
| Observability | Langfuse |
| Evaluation | Ragas |
| Deployment | Docker Compose + Nginx + systemd |

---

## Phase Checklist

### Phase 1 — Foundation (Day 1–3)
- [x] `.env` — new model names, PostgreSQL URL, Langfuse keys
- [x] `config.py` — escalation model, pgvector settings, confidence threshold
- [x] `requirements.txt` — pgvector, langgraph, langfuse, crawl4ai, trafilatura
- [x] `docker-compose.yml` — PostgreSQL+pgvector, Langfuse container
- [x] `models/database.py` — DocumentChunk (pgvector+HNSW+GIN), ChatFeedback

### Phase 2 — Smart Ingestion Pipeline (Day 4–8)
- [ ] `services/crawler_service.py` — Crawl4AI + Trafilatura extraction
- [ ] `services/pdf_service.py` — PyMuPDF + OCR fallback
- [ ] `services/page_classifier.py` — Rule-based category/trust scoring
- [ ] `services/chunking_service.py` — LlamaIndex SemanticChunker
- [ ] `services/ingestion_pipeline.py` — Full orchestrator
- [ ] `services/pgvector_store.py` — Hybrid search (BM25 + vector + trust + recency)
- [ ] `services/embeddings.py` — Ollama nomic-embed-text
- [ ] Celery task for scheduled recrawl

### Phase 3 — Intelligence Layer (Day 9–14)
- [ ] `services/intent_router.py` — Rule-based keyword/regex classifier
- [ ] `services/query_rewriter.py` — Qwen 3B query expansion
- [ ] `services/reranker.py` — ms-marco cross-encoder
- [ ] `services/llm_service.py` — Structured output, 3B/7B routing
- [ ] `services/memory.py` — Redis compressed session memory
- [ ] `services/graph.py` — LangGraph state machine

### Phase 4 — Integration (Day 15–20)
- [ ] `services/rag_pipeline.py` — Rewired to use LangGraph
- [ ] `api/chat.py` — Memory, structured response, feedback
- [ ] `models/schemas.py` — Structured output, injection filter
- [ ] `core/content_filter.py` — Profanity + injection protection
- [ ] `services/observability.py` — Langfuse tracing
- [ ] `main.py` — Updated lifespan, new service init

### Phase 5 — Frontend (Day 21–26)
- [x] Next.js app with MITS Copilot UI
- [x] Quick actions, citations, confidence indicator
- [x] Voice input, PDF upload
- [x] Thumbs up/down feedback

### Phase 6 — Production Polish (Day 27–30)
- [x] Ragas evaluation suite (`scripts/evaluate.py`)
- [x] CORS lockdown, security hardening
- [x] Nginx + systemd config
- [x] Load testing, monitoring dashboards
- [x] Documentation

---

## Complete File Map

### Backend — Modified Files
```
backend/
├── .env                          # ✅ Done — new models, PG, Langfuse
├── requirements.txt              # ✅ Done — all new deps
├── docker-compose.yml            # ✅ Done — PG+pgvector, Langfuse
├── app/
│   ├── config.py                 # ✅ Done — escalation model, thresholds
│   ├── main.py                   # Phase 4 — new service init
│   ├── models/
│   │   ├── database.py           # ✅ Done — DocumentChunk, ChatFeedback, pgvector
│   │   └── schemas.py            # Phase 4 — structured output schemas
│   ├── api/
│   │   ├── chat.py               # Phase 4 — memory, structured response
│   │   ├── admin.py              # Phase 4 — new admin endpoints
│   │   ├── documents.py          # Phase 4 — pipeline-based upload
│   │   └── health.py             # Phase 4 — new health checks
│   ├── services/
│   │   ├── crawler_service.py    # Phase 2 — NEW: Crawl4AI + Trafilatura
│   │   ├── pdf_service.py        # Phase 2 — NEW: PyMuPDF + OCR
│   │   ├── page_classifier.py    # Phase 2 — NEW: category/trust scoring
│   │   ├── chunking_service.py   # Phase 2 — NEW: LlamaIndex semantic chunks
│   │   ├── ingestion_pipeline.py # Phase 2 — NEW: full orchestrator
│   │   ├── pgvector_store.py     # Phase 2 — NEW: hybrid search
│   │   ├── embeddings.py         # Phase 2 — rewrite for Ollama
│   │   ├── intent_router.py      # Phase 3 — NEW: rule-based routing
│   │   ├── query_rewriter.py     # Phase 3 — NEW: Qwen 3B rewriter
│   │   ├── reranker.py           # Phase 3 — NEW: cross-encoder
│   │   ├── llm_service.py        # Phase 3 — structured output, dual model
│   │   ├── memory.py             # Phase 3 — NEW: Redis session memory
│   │   ├── graph.py              # Phase 3 — NEW: LangGraph state machine
│   │   ├── rag_pipeline.py       # Phase 4 — rewire to LangGraph
│   │   ├── observability.py      # Phase 4 — NEW: Langfuse tracing
│   │   ├── cache_service.py      # Phase 4 — semantic cache upgrade
│   │   ├── analytics.py          # Phase 4 — enhanced metrics
│   │   ├── vector_store.py       # DEPRECATED → pgvector_store.py
│   │   ├── document_processor.py # DEPRECATED → ingestion_pipeline.py
│   │   └── web_scraper.py        # DEPRECATED → crawler_service.py
│   ├── core/
│   │   ├── content_filter.py     # Phase 4 — NEW: injection + profanity
│   │   ├── security.py           # unchanged
│   │   ├── rate_limiter.py       # unchanged
│   │   └── logging_config.py     # unchanged
│   └── utils/
│       └── text_splitter.py      # DEPRECATED → chunking_service.py
├── scripts/
│   ├── evaluate.py               # Phase 6 — NEW: Ragas eval suite
│   └── migrate_faiss_to_pg.py    # Phase 2 — NEW: migration script
```

---

## Key Design Decisions

### 1. Why Qwen 3B + 7B (not 7B only)
- 3B responds in 2–4s on CPU, 7B takes 5–8s
- 80% of student questions are simple → 3B handles them
- Complex multi-hop questions escalate to 7B
- Net result: better UX, higher concurrency

### 2. Why Rule Router (not LLM router)
- Phi-4 Mini misclassified "NOC" as "Non Official Certificate"
- Keyword/regex is 100% reliable for college domain
- Zero latency vs 1–2s for LLM classification

### 3. Why pgvector (not FAISS)
- SQL filtering: `WHERE category='placement' AND department='cse'`
- Trust scores: official pages rank higher
- Recency: 2026 notices beat 2022 content
- Persistence: survives restarts, easy backups
- Hybrid: BM25 + vector in single query

### 4. Why Crawl4AI (not BeautifulSoup)
- Renders JavaScript (many college pages need it)
- Auto-removes navbars, footers, menus
- Outputs clean Markdown (ideal for chunking)
- Handles pagination and multi-page content

### 5. Why Semantic Chunking (not fixed-size)
- Fixed 512-char splits break mid-sentence
- Semantic chunker preserves headings + paragraphs
- Each chunk is a complete, meaningful unit
- Better embedding quality → better retrieval

### 6. Why Compressed Memory (not raw buffer)
- Raw: stores full conversation (wastes context window)
- Compressed: `{"branch": "iot", "year": "3rd"}` — 20 tokens vs 500
- Enables context-aware answers across turns

---

## Capacity (Dell R750xs, 62GB RAM, CPU-only)

| Metric | Current | After Upgrade |
|---|---|---|
| Simple response | 1–3s | 2–4s (3B) |
| Complex response | N/A | 5–8s (7B) |
| Concurrent users | ~30 | 50–100 (w/ caching) |
| RAM usage | ~8GB | ~20–25GB |
| Answer quality | Basic | Production-grade |
| Retrieval accuracy | ~60% | ~85%+ |
| Data freshness | Manual upload | Auto-crawl weekly |
| Hallucination rate | High | <5% (guard + grounding) |
