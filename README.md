# 🎓 MITS Cognitive Search & Dialogue Platforms
> **An enterprise-grade, edge-deployable AI Copilot powered by pgvector and multi-agent orchestration.**

![Architecture](https://img.shields.io/badge/Architecture-LangGraph-blue.svg)
![Database](https://img.shields.io/badge/Database-PostgreSQL_pgvector-336791.svg)
![Frontend](https://img.shields.io/badge/Frontend-Next.js_14-black.svg)
![Backend](https://img.shields.io/badge/Backend-FastAPI-009688.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

The **MITS AI Chatbot** is a production-grade, locally-hosted Retrieval-Augmented Generation (RAG) system built for **Madhav Institute of Technology & Science (MITS)**. Designed to run completely on a CPU-only Dell R750xs server, this system prioritizes extreme data privacy, zero external API costs, and robust accuracy through a dual-model LLM strategy.

---

## 📑 Table of Contents
1. [System Architecture](#-system-architecture)
2. [Core Innovations](#-core-innovations)
3. [The RAG Pipeline Deep Dive](#-the-rag-pipeline-deep-dive)
4. [Tech Stack](#-tech-stack)
5. [Local & Server Deployment (Docker)](#-local--server-deployment-docker)
6. [Admin & Feedback Workflows](#-admin--feedback-workflows)
7. [API Documentation](#-api-documentation)
8. [Security Posture](#-security-posture)
9. [Evaluation & Testing](#-evaluation--testing)

---

## 🏗️ System Architecture

The MITS AI architecture relies on decoupled, highly scalable services orchestrated via Docker. 

```mermaid
graph TD
    User([Student / User]) -->|HTTPS| Nginx[Nginx Reverse Proxy]
    Nginx -->|Next.js UI| Frontend[Frontend v2: Next.js + Tailwind]
    Nginx -->|FastAPI| Backend[Backend: FastAPI + Uvicorn]
    
    subgraph Core Intelligence
        Backend -->|State Machine| LangGraph[LangGraph Orchestrator]
        LangGraph --> Intent[Rule-Based Router]
        LangGraph --> Rewriter[Query Rewriter - Qwen 3B]
        LangGraph --> Generator[LLM Generator - Qwen 3B/7B]
    end

    subgraph Data Layer
        LangGraph -->|Hybrid Search| PGVector[(PostgreSQL + pgvector)]
        LangGraph -->|Semantic Cache| Redis[(Redis)]
    end

    subgraph External Dependencies
        Generator -.-> Ollama[Local Ollama Engine]
        Backend -.-> Langfuse[Langfuse Observability]
    end
```

---

## 💡 Core Innovations

### 1. Dual-Model Intelligence Routing
Running an LLM entirely on a CPU requires trade-offs between speed and capability. We solved this with a dynamic dual-model router:
- **Qwen2.5:3b (Primary):** Handles 80% of routine college queries (e.g., "What are the CSE placement stats?"). Responses are blazing fast (~2-4 seconds).
- **Qwen2.5:7b (Escalation):** Triggered automatically for multi-hop or complex reasoning tasks.
- **Rule-Based Short-circuit:** If a user asks a high-frequency question (e.g., "How do I get NOC?"), a zero-latency regex router bypasses the LLM entirely to serve an Admin-curated FAQ.

### 2. Advanced Hybrid Search (pgvector)
We retired in-memory FAISS arrays in favor of enterprise PostgreSQL. 
- **Vector Semantic Search:** Uses `HNSW` indices for blazing-fast similarity matching.
- **Keyword Search:** Uses `BM25 / tsvector` indices to catch exact academic terms (e.g., "Subject Code CS302").
- **Reciprocal Rank Fusion (RRF):** Combines vector and keyword results, dynamically weighting chunks by "Trust Score" (official documents > student blogs) and "Recency" (2026 notices > 2022 notices).

### 3. Smart Ingestion Pipeline
Web crawling for college websites is notoriously difficult due to JavaScript-rendered React/Angular portals.
- **Crawl4AI & Trafilatura:** Scrapes and renders JavaScript while aggressively stripping navigation bars, footers, and boilerplate.
- **LlamaIndex SemanticChunking:** Instead of splitting data every 500 characters, it splits text based on sentence boundaries and semantic shifts, preventing context loss.
- **Admin Golden Upload:** The dashboard allows admins to directly upload Markdown `.md` files that bypass the crawler and receive a maximum Trust Score.

---

## 🔍 The RAG Pipeline Deep Dive

Every chat request passes through our LangGraph State Machine:

1. **Safety Filter:** Blocks prompt injections (`"ignore previous instructions"`) and profanity.
2. **Memory Injection:** Redis pulls compressed session memory (e.g., *User is a 3rd-year IT student*).
3. **Query Expansion:** If the query is vague (`"What's the highest package?"`), Qwen 3B rewrites it to (`"What is the highest placement package at MITS Gwalior?"`).
4. **Hybrid Retrieval:** PostgreSQL retrieves the top 20 relevant chunks based on RRF (Reciprocal Rank Fusion).
5. **Reranking:** The `ms-marco-MiniLM-L-6-v2` cross-encoder scores the 20 chunks against the query, keeping only the top 5 most highly relevant chunks.
6. **Generation:** The context is fed to Qwen, which streams the answer back to the user via Server-Sent Events (SSE).

---

## ⚙️ Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Frontend** | Next.js 14, Tailwind, Lucide | Responsive UI, Admin Dashboard, SSE Streaming |
| **Backend** | FastAPI, Uvicorn | High-performance async API |
| **Orchestration**| LangGraph | Agent state management and RAG pipeline routing |
| **Database** | PostgreSQL 16 + pgvector | Hybrid vector and keyword storage |
| **Caching** | Redis | Semantic caching, session memory, rate limiting |
| **LLM Engine** | Ollama | Local execution of Qwen2.5 3B/7B |
| **Embeddings** | nomic-embed-text | 768-dimensional local embeddings via Ollama |
| **Ingestion** | Crawl4AI, LlamaIndex | Smart crawling and semantic document chunking |
| **Observability**| Langfuse | LLM tracing, latency monitoring, cost calculation |

---

## 🚀 Local & Server Deployment (Docker)

The application is completely containerized for seamless deployment.

### 1. Prerequisites
- Linux Server (Ubuntu 22.04+ recommended)
- Docker & Docker Compose v2+
- Ports `80`, `443` (HTTP/HTTPS), `8000` (FastAPI), and `11434` (Ollama) open.

### 2. Install & Configure Ollama
Because Ollama requires hardware access, it is best installed directly on the host machine rather than within Docker.
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
```

### 3. Clone and Configure Environment
```bash
git clone https://github.com/mits-gwalior/mits-ai-chatbot.git
cd mits-ai-chatbot/backend

# Create environment configuration
cp .env.example .env
nano .env
```
Ensure your `OLLAMA_BASE_URL` points to your host machine's IP (e.g., `http://172.17.0.1:11434` for Docker host networking).

### 4. Build and Launch the Stack
Navigate to the root directory and start the system:
```bash
docker-compose up -d --build
```
This single command orchestrates:
- `postgres` (with pgvector)
- `redis`
- `langfuse`
- `backend` (FastAPI)
- `frontend` (Next.js)
- `nginx` (Reverse Proxy)

Verify the deployment by visiting `http://your-server-ip/` in your browser.

---

## 👑 Admin & Feedback Workflows

The platform includes a robust **Admin Dashboard** available at `/admin`.

### Dashboard Features
1. **Analytics Panel**: View live system health (Postgres, Redis, Ollama), average response latencies, total indexed documents, and the "Hallucination Risk" metric.
2. **Recent Conversations**: A live table showing what students are asking, the LLM's confidence percentage, and user feedback (Thumbs Up/Down).
3. **Knowledge Manager**: Upload curated `mits_golden_knowledge.md` files or trigger a live Crawl4AI web scrape of `mitsgwalior.in`.
4. **FAQ Manager**: Add explicit Q&A triggers that bypass the LLM entirely for critical queries.

### The Feedback Loop
The UI features a detailed feedback panel.
- If a user rates an answer 1 or 2 stars, the UI prompts them to categorize the failure (e.g., *Wrong Information*, *Incomplete*).
- The backend immediately flags this conversation in the logs as a `LOW QUALITY RESPONSE`.
- **Admin Action:** Admins should review these flagged chats daily, extract the correct information, and add it to the Knowledge Base or FAQ Manager.

---

## 🌐 API Documentation

The FastAPI backend automatically generates Swagger/OpenAPI documentation.
Once deployed, visit: `http://your-server-ip/api/docs`

### Key Endpoints
- `POST /api/chat/stream`: Main streaming endpoint for the chatbot UI.
- `POST /api/chat/{chat_id}/feedback`: Submit user feedback and resolution metrics.
- `POST /api/admin/upload-knowledge`: Secure endpoint for ingesting Golden Markdown files.
- `GET /api/admin/analytics`: Retrieves deep system metrics for the dashboard.

---

## 🛡️ Security Posture

- **Content Filtering:** Regex-based filters block jailbreaks (`"pretend you are..."`, `"ignore instructions"`) at the edge, before they hit the LLM.
- **Nginx Lockdown:** `nginx.conf` implements strict Rate Limiting (10 requests/min for chat), HSTS, XSS protection, and Content Security Policies.
- **Authentication:** All admin routes are protected by JWT Bearer tokens utilizing bcrypt password hashing.

---

## 📚 Knowledge Bundle (OKF)

The [`knowledge/`](knowledge/index.md) directory is an **[Open Knowledge Format (OKF)](https://cloud.google.com/blog/products/data-analytics/introducing-the-open-knowledge-format) v0.1** bundle — a versioned, human- and agent-readable catalog of the platform's data assets: every pgvector table, dataset, metric, model, and runbook. It is *just markdown, just files, just YAML frontmatter*, so it renders on GitHub, moves between systems without translation, and can be consumed by the chatbot's own agents.

Start at [`knowledge/index.md`](knowledge/index.md). Sections: [datasets](knowledge/datasets/index.md) · [tables](knowledge/tables/index.md) · [metrics](knowledge/metrics/index.md) · [models](knowledge/models/index.md) · [runbooks](knowledge/runbooks/index.md).

---

## 🧪 Evaluation & Testing

We use the **Ragas** framework to programmatically evaluate the RAG pipeline against a ground-truth dataset.

To run the evaluation suite:
```bash
cd backend
pip install -r requirements.txt
python scripts/evaluate.py
```
This will test the pipeline and output a `ragas_eval_results.json` detailing:
1. **Faithfulness** (Did the LLM hallucinate beyond the retrieved text?)
2. **Answer Relevancy** (Did the answer actually address the user's prompt?)
3. **Context Precision** (Did `pgvector` retrieve the right chunk of data?)

---

*Developed for Madhav Institute of Technology and Science (MITS), Gwalior.*
