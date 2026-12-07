<div align="center">

# 🎓 MITS AI Copilot
### Cognitive Campus Search & Intelligent Dialogue Platform

[![Next.js](https://img.shields.io/badge/Next.js_16-black?style=for-the-badge&logo=next.js&logoColor=white)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-316192?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![pgvector](https://img.shields.io/badge/pgvector-HNSW-4169E1?style=for-the-badge&logoColor=white)](https://github.com/pgvector/pgvector)
[![LangGraph](https://img.shields.io/badge/LangGraph-Multi--Agent-FF6F00?style=for-the-badge&logo=langchain&logoColor=white)](https://langchain-ai.github.io/langgraph/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-MIT-22c55e?style=for-the-badge)](LICENSE)

<p align="center">
  <strong>An enterprise-grade, edge-deployable AI Assistant built for Madhav Institute of Technology & Science (MITS Gwalior).</strong><br>
  Combining Multi-Agent Orchestration, PostgreSQL Hybrid Search, Student Portal Function Calling, and Automated RAG Evaluation.
</p>

[Explore Features](#-key-features) • [Live Demo & UI](#-screenshots--interactive-ui) • [System Architecture](#-system-architecture) • [Tech Stack](#-tech-stack) • [Quickstart](#-installation--quickstart) • [API Reference](#-api-reference)

<br>

<!-- Hero Demo Showcase -->
<p align="center">
  <img src="YOUR_DEMO_GIF_URL" alt="MITS AI Copilot Interactive Demo" width="92%" style="border-radius: 12px; box-shadow: 0 10px 30px rgba(0,0,0,0.15);">
</p>

</div>

---

## 📌 Overview

Navigating university portals, departmental circulars, exam schedules, and administrative workflows can be frustrating and fragmented. **MITS AI Copilot** bridges this gap with a modern, domain-tailored Conversational AI and Retrieval-Augmented Generation (RAG) platform.

Designed to operate seamlessly on local institutional infrastructure (Dell R750xs CPU-only server) or accelerate via ultra-low-latency Cloud inference (Groq), the system provides instant, cited, and hallucination-guarded answers to students, faculty, and visitors.

### 🌟 Why MITS AI Copilot?
* **Zero Hallucination Tolerance:** Grounded in official college documents with reciprocal rank fusion (RRF) and dynamic confidence scoring.
* **Student Portal Tool Calling:** Secure OAuth 2.0 PKCE authentication with the MITS NbN portal enabling automated No-Dues clearance checks, NOC applications, and Bonafide certificate requests.
* **Instantaneous Response Latency:** Dual-model inference routes routine questions to Groq Cloud (~300ms) with local Ollama CPU fallbacks.
* **Autonomous Ingestion & Knowledge Graph:** Continuous web crawling via Crawl4AI, semantic chunking, and relationship mapping across departments, faculties, and laboratories.

---

## 🚀 Key Features

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🧠 Multi-Agent Orchestration</h3>
      <ul>
        <li><b>LangGraph State Machine:</b> Orchestrates safety checks, intent routing, query expansion, and context synthesis.</li>
        <li><b>Deterministic Rule Router:</b> Zero-latency regex short-circuit for high-frequency queries (NOC, syllabus, fee schedules).</li>
        <li><b>Typo-Tolerant Intent Matching:</b> Levenshtein-based greeting fast-path and domain-specific query expansion.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>⚡ Dual-Model Speed Engine</h3>
      <ul>
        <li><b>Primary Cloud Model:</b> <code>Qwen 2.5 27B</code> on Groq for sub-second streaming answers (~300ms).</li>
        <li><b>Escalation Model:</b> <code>GPT-OSS 120B</code> dynamically dispatched for multi-hop academic reasoning.</li>
        <li><b>Local Fallback:</b> Native Ollama support (<code>Qwen 2.5 3B/7B</code>) for fully air-gapped, privacy-first environments.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🔍 Enterprise Hybrid Retrieval</h3>
      <ul>
        <li><b>pgvector + BM25:</b> HNSW vector embeddings combined with PostgreSQL <code>tsvector</code> keyword indexing.</li>
        <li><b>Reciprocal Rank Fusion (RRF):</b> Dynamically weighs vector similarity, keyword match, trust scores, and recency.</li>
        <li><b>Cross-Encoder Reranker:</b> <code>ms-marco-MiniLM-L-6-v2</code> filters the top 20 retrieved candidates to the 5 most precise chunks.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🎓 Student Portal Live Tools</h3>
      <ul>
        <li><b>OAuth 2.0 PKCE Integration:</b> Secure student authentication directly against the MITS NbN portal.</li>
        <li><b>Automated Service Discovery:</b> Real-time checking of attendance, No-Dues clearance, and fee status.</li>
        <li><b>Document Action Hooks:</b> One-click generation of Bonafide requests and digital NOC status tracking.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🕸️ Campus Knowledge Graph</h3>
      <ul>
        <li><b>Entity-Relationship Network:</b> Maps departments, faculty members, designated labs, research domains, and courses.</li>
        <li><b>Fuzzy Entity Matching:</b> Powered by <code>pg_trgm</code> similarity and multi-hop neighborhood expansion.</li>
        <li><b>Additive Graph Context:</b> Injects verified relational facts directly into the retrieval state.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>📊 Admin & Quality Operations</h3>
      <ul>
        <li><b>Executive Dashboard:</b> Live health checks (Postgres, Redis, Groq, Ollama), latency distributions, and query metrics.</li>
        <li><b>Failed Query Triage:</b> Detects unhandled queries and converts them into 1-click FAQ triggers.</li>
        <li><b>RAGAS Automated Quality Gate:</b> Automated evaluation of Faithfulness, Answer Relevancy, and Context Precision.</li>
      </ul>
    </td>
  </tr>
</table>

---

## 📸 Screenshots & Interactive UI

<div align="center">

### 💻 Student Experience — AI Copilot UI

| Student Chat Interface | Student Portal Integration & Auth |
| :---: | :---: |
| <img src="YOUR_HOMEPAGE_IMAGE_URL" alt="Chat UI with Streaming Responses & Citations" width="100%"/> | <img src="YOUR_STUDENT_PORTAL_IMAGE_URL" alt="NbN Student Auth & Tool Calling Modal" width="100%"/> |
| *Streaming markdown responses, source trust badges, and quick actions* | *OAuth 2.0 PKCE authentication with MITS NbN student services* |

<br>

### 🛡️ Administrative & Intelligence Suite

| Real-Time System Analytics | Knowledge Graph Visualizer |
| :---: | :---: |
| <img src="YOUR_ADMIN_DASHBOARD_IMAGE_URL" alt="Admin Analytics & Health Dashboard" width="100%"/> | <img src="YOUR_KNOWLEDGE_GRAPH_IMAGE_URL" alt="Interactive Campus Knowledge Graph" width="100%"/> |
| *System vitals, hallucination risk metrics, and latency breakdowns* | *Entity-relationship explorer mapping faculty, departments, and labs* |

<br>

| Ragas RAG Evaluation Suite | Knowledge & FAQ Management |
| :---: | :---: |
| <img src="YOUR_RAGAS_ANALYTICS_IMAGE_URL" alt="Automated Ragas Benchmark Suite" width="100%"/> | <img src="YOUR_KNOWLEDGE_MANAGER_IMAGE_URL" alt="Knowledge Base & FAQ Manager" width="100%"/> |
| *Continuous benchmarking of faithfulness and context precision* | *Curated Golden Knowledge upload and automated web scraper triggers* |

</div>

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    subgraph ClientLayer["🖥️ Frontend Client (Next.js 16 + Tailwind v4)"]
        User(["👤 Student / Faculty / Admin"]) --> UI["MITS Copilot Interface"]
        UI --> Stream["SSE Streaming Listener"]
        UI --> AuthModal["NbN Portal / Google OAuth"]
    end

    subgraph Gateway["🚪 Reverse Proxy & Security"]
        Stream --> NGINX["Nginx / Gateway"]
        NGINX --> FastAPIRouter["FastAPI 0.115 Engine"]
    end

    subgraph IntelligenceLayer["🧠 Orchestration & Intelligence Layer"]
        FastAPIRouter --> Filter["🛡️ Safety Guard (Prompt Injection & Profanity)"]
        Filter --> RedisCache{"⚡ Redis Semantic Cache"}
        
        RedisCache -- "Cache Hit (<50ms)" --> UI
        RedisCache -- "Cache Miss" --> StateMachine["LangGraph State Orchestrator"]
        
        StateMachine --> IntentRouter{"Intent Router"}
        IntentRouter -- "High-Frequency FAQ" --> InstantAns["Deterministic Answer"]
        IntentRouter -- "Complex Query" --> Rewriter["Query Rewriter (Domain Expansion)"]
        
        Rewriter --> HybridRetrieve["Hybrid Retrieval Engine"]
    end

    subgraph DataLayer["💾 Multi-Modal Data Layer"]
        HybridRetrieve --> VectorSearch[("PostgreSQL 16 + pgvector<br>(HNSW Semantic Match)")]
        HybridRetrieve --> KeywordSearch[("PostgreSQL FTS<br>(BM25 tsvector)")]
        HybridRetrieve --> GraphSearch[("Campus Knowledge Graph<br>(NetworkX + Entities)")]
        
        VectorSearch & KeywordSearch & GraphSearch --> RRF["Reciprocal Rank Fusion (RRF)<br>+ Trust Score & Recency Weighting"]
    end

    subgraph GenerationLayer["🎯 Reranking & LLM Generation"]
        RRF --> Reranker["Cross-Encoder Reranker<br>(ms-marco-MiniLM-L-6-v2)"]
        Reranker --> TopK["Top 5 Ranked Chunks"]
        TopK --> Generator["Dual-Model LLM Generator"]
        
        Generator --> GroqCloud["⚡ Groq API (Primary: Qwen 27B / GPT 120B)"]
        Generator -. "Offline Fallback" .-> LocalOllama["💻 Local Ollama (Qwen 3B / 7B)"]
        
        Generator --> NbNTools["🔧 Tool Calling: MITS NbN API (No-Dues / NOC / Profile)"]
    end

    subgraph ObservabilityLayer["📈 Observability & Quality Assurance"]
        FastAPIRouter --> Langfuse["Langfuse Tracing & Latency Telemetry"]
        FastAPIRouter --> Ragas["Ragas Automated Quality Gate"]
    end

    InstantAns & GroqCloud & LocalOllama --> Stream
```

---

## 🛠️ Tech Stack

<div align="center">

| Domain | Technologies Used |
| :--- | :--- |
| **Frontend UI** | ![Next.js](https://img.shields.io/badge/Next.js_16-black?style=flat-square&logo=next.js) ![React](https://img.shields.io/badge/React_19-20232A?style=flat-square&logo=react) ![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS_v4-38B2AC?style=flat-square&logo=tailwind-css) ![TypeScript](https://img.shields.io/badge/TypeScript-007ACC?style=flat-square&logo=typescript) ![Framer Motion](https://img.shields.io/badge/Framer_Motion-black?style=flat-square&logo=framer) |
| **Backend API** | ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi) ![Python](https://img.shields.io/badge/Python_3.11-3776AB?style=flat-square&logo=python) ![Uvicorn](https://img.shields.io/badge/Uvicorn-499848?style=flat-square&logo=gunicorn) ![Pydantic](https://img.shields.io/badge/Pydantic_v2-E92063?style=flat-square&logo=pydantic) ![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy_2.0-D71F00?style=flat-square&logo=sqlalchemy) |
| **Orchestration & AI** | ![LangGraph](https://img.shields.io/badge/LangGraph-FF6F00?style=flat-square&logo=langchain) ![Groq](https://img.shields.io/badge/Groq_Cloud_API-F55036?style=flat-square) ![Ollama](https://img.shields.io/badge/Ollama_Qwen2.5-black?style=flat-square&logo=ollama) ![Sentence Transformers](https://img.shields.io/badge/HuggingFace-MiniLM-FFD21E?style=flat-square&logo=huggingface) |
| **Databases & Cache** | ![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-336791?style=flat-square&logo=postgresql) ![pgvector](https://img.shields.io/badge/pgvector-HNSW-4169E1?style=flat-square) ![Redis](https://img.shields.io/badge/Redis_7-DC382D?style=flat-square&logo=redis) ![NetworkX](https://img.shields.io/badge/NetworkX-Knowledge_Graph-blue?style=flat-square) |
| **Ingestion & Data** | ![Crawl4AI](https://img.shields.io/badge/Crawl4AI-Smart_Crawler-blueviolet?style=flat-square) ![Trafilatura](https://img.shields.io/badge/Trafilatura-Extraction-green?style=flat-square) ![PyMuPDF](https://img.shields.io/badge/PyMuPDF-PDF_Processing-orange?style=flat-square) ![LlamaIndex](https://img.shields.io/badge/LlamaIndex-Semantic_Chunking-purple?style=flat-square) |
| **DevOps & Testing** | ![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?style=flat-square&logo=docker) ![Celery](https://img.shields.io/badge/Celery-Task_Queue-37814A?style=flat-square&logo=celery) ![Langfuse](https://img.shields.io/badge/Langfuse_v2-Telemetry-black?style=flat-square) ![Ragas](https://img.shields.io/badge/RAGAS-Evaluation_Gate-teal?style=flat-square) |

</div>

---

## ⚡ Installation & Quickstart

### 📦 Option 1: Docker Compose (Recommended)

The quickest way to deploy the complete stack (Postgres + pgvector, Redis, FastAPI, Celery, Langfuse, Ollama, and Next.js frontend):

```bash
# 1. Clone the repository
git clone https://github.com/mits-gwalior/mits-chatbot.git
cd mits-chatbot

# 2. Configure backend environment
cp backend/.env.example backend/.env

# 3. Launch all services
docker compose up -d --build
```

#### Service URLs
* **Frontend Web Application:** [`http://localhost:3100`](http://localhost:3100)
* **Backend API & Swagger Docs:** [`http://localhost:8100/docs`](http://localhost:8100/docs)
* **Langfuse Observability:** [`http://localhost:3001`](http://localhost:3001)
* **PostgreSQL + pgvector:** `localhost:5433`

---

### 💻 Option 2: Local Development Setup

#### 1. Prerequisites
* **Node.js:** v20.x or higher
* **Python:** 3.11+
* **PostgreSQL 16** with `pgvector` extension enabled
* **Redis 7+**

#### 2. Backend Setup
```bash
cd backend

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: .\venv\Scripts\activate

# Install dependencies (CPU-optimized torch included)
pip install -r requirements.txt

# Setup environment variables
cp .env.example .env

# Run database migrations and start server
uvicorn app.main:app --host 0.0.0.0 --port 8100 --reload
```

#### 3. Frontend Setup
```bash
cd frontend-v2

# Install dependencies
npm install

# Setup environment variables
cp .env.example .env.local

# Start development server
npm run dev
```
Visit [`http://localhost:3000`](http://localhost:3000) in your browser.

---

## 🔐 Environment Variables

Create `.env` in the `backend/` directory based on the following template:

```ini
# ── Application Settings ──────────────────────────────────────
APP_NAME="MITS AI Chatbot"
APP_VERSION="2.0.0"
DEBUG=false
LOG_LEVEL="INFO"
PORT=8100

# ── Database & Cache ──────────────────────────────────────────
DATABASE_URL=postgresql+asyncpg://mits:mits_password@localhost:5432/mits_chatbot
REDIS_URL=redis://localhost:6379/0

# ── Groq Cloud LLM (Ultra-Fast Inference Backend) ─────────────
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=qwen/qwen3.8-27b
GROQ_ESCALATION_MODEL=openai/gpt-oss-120b

# ── Ollama Service (Embeddings & Offline Fallback) ─────────────
OLLAMA_BASE_URL=http://localhost:11434
EMBEDDING_MODEL=nomic-embed-text
OLLAMA_MODEL=qwen2.5:3b

# ── Security & Authentication ─────────────────────────────────
SECRET_KEY=generate_a_secure_random_string_here
ADMIN_USERNAME=admin
ADMIN_PASSWORD=create_a_strong_password_here
ACCESS_TOKEN_EXPIRE_MINUTES=60

# ── MITS NbN Student Portal (OAuth 2.0 PKCE) ──────────────────
NBN_BASE_URL=https://nbn.mitsgwalior.in
NBN_CLIENT_ID=your_nbn_client_id_here
NBN_CLIENT_SECRET=your_nbn_client_secret_here
NBN_REDIRECT_URI=http://localhost:8100/api/auth/nbn/callback
NBN_SCOPES="profile:read no-dues:read noc:read bonafide:read"

# ── Observability & Monitoring ────────────────────────────────
LANGFUSE_ENABLED=false
LANGFUSE_PUBLIC_KEY=your_langfuse_public_key
LANGFUSE_SECRET_KEY=your_langfuse_secret_key
LANGFUSE_HOST=http://localhost:3001
```

> [!WARNING]
> Never commit actual passwords, private keys, or API tokens to source control. Always use environment variables or secret vaults.

---

## 📁 Project Structure

```
mits-chatbot/
├── backend/
│   ├── app/
│   │   ├── api/                 # REST endpoints (chat, admin, graph, nbn_auth, ragas)
│   │   ├── core/                # Security, rate limiting, and content moderation
│   │   ├── models/              # SQLAlchemy models & Pydantic validation schemas
│   │   ├── services/            # Core business logic
│   │   │   ├── graph.py         # LangGraph state machine orchestrator
│   │   │   ├── pgvector_store.py# Hybrid search (BM25 + HNSW + RRF)
│   │   │   ├── reranker.py      # Cross-encoder reranking
│   │   │   ├── llm_service.py   # Groq & Ollama dual-model client
│   │   │   ├── nbn_api_service.py# Student portal tool calling integration
│   │   │   ├── crawler_service.py# Crawl4AI smart website crawler
│   │   │   └── ingestion_pipeline.py # Document parser & chunker
│   │   ├── celery_app.py        # Background asynchronous task queue
│   │   ├── config.py            # Pydantic Settings management
│   │   └── main.py              # Application entrypoint & lifecycle hooks
│   ├── scripts/
│   │   ├── evaluate.py          # Automated Ragas quality benchmark suite
│   │   └── build_graph.py       # Knowledge graph construction script
│   └── requirements.txt         # Production backend dependencies
│
├── frontend-v2/
│   ├── src/
│   │   ├── app/                 # Next.js 16 App Router (Chat, Admin, Dev)
│   │   └── components/          # Reusable React components
│   │       ├── ChatComponent.tsx# Main streaming chat window
│   │       ├── StudentAuthModal.tsx # NbN & Google OAuth dialog
│   │       ├── MitsPortalsModal.tsx # MITS ERP/LMS portal directory
│   │       └── admin/           # Analytics, Knowledge Graph & FAQ panels
│   └── package.json             # Next.js dependencies & scripts
│
├── data/
│   ├── documents/               # Curated MITS circulars & Golden Knowledge
│   └── ragas_benchmark_dataset.json # Ground-truth RAG evaluation dataset
├── deployment/                  # Nginx configs & Systemd service definitions
└── docker-compose.yml           # Multi-container orchestration specification
```

---

## 📡 API Reference

Explore interactive API documentation at `http://localhost:8100/docs` (Swagger UI) or `/redoc`.

### 🔑 Key Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/chat/stream` | Stream chat response using SSE, LangGraph, and RRF retrieval |
| `POST` | `/api/chat/{session_id}/feedback` | Submit student ratings, thumbs up/down, and issue classifications |
| `GET` | `/api/auth/nbn/authorize` | Initiate OAuth 2.0 PKCE flow for student portal access |
| `POST` | `/api/admin/login` | Secure JWT authentication for administrative staff |
| `GET` | `/api/admin/analytics/overview` | Fetch live latency, hallucination risk, and query statistics |
| `GET` | `/api/admin/graph/stats` | Retrieve Knowledge Graph health, entity counts, and relationships |
| `GET` | `/api/admin/ragas/runs` | List automated Ragas pipeline evaluation benchmarks |
| `POST` | `/api/admin/crawler/trigger` | Trigger Crawl4AI background scrape of `mitsgwalior.in` |

---

## 🗺️ Roadmap & Future Enhancements

- [x] **Hybrid pgvector Retrieval:** Combined HNSW vector similarity with BM25 keyword matching.
- [x] **LangGraph Orchestrator:** Dynamic intent routing, query rewriting, and injection guard.
- [x] **Student Portal Live Integration:** Direct tool calling for No-Dues and certificates.
- [x] **Knowledge Graph Expansion:** Department-to-faculty-to-laboratory entity mapping.
- [ ] **Bilingual Voice Interface:** Real-time conversational speech interaction in Hindi & English.
- [ ] **WhatsApp & Telegram Bots:** Lightweight messaging webhooks for mobile student outreach.
- [ ] **Smart Campus Notifications:** Real-time push alerts for exam circulars and placement drives.
- [ ] **Fine-Tuned Campus SLM:** Small language model fine-tuned on verified academic handbooks.

---

## 🤝 Contributing

Contributions are welcomed! Follow these steps:

1. **Fork** the repository.
2. Create a feature branch: `git checkout -b feature/amazing-feature`
3. Commit your changes: `git commit -m 'feat: add amazing feature'`
4. Push to branch: `git push origin feature/amazing-feature`
5. Open a **Pull Request**.

---

## 📄 License

Distributed under the **MIT License**. See [`LICENSE`](LICENSE) for more information.

---

## 👨‍💻 Authors & Contact

Developed with ❤️ for **Madhav Institute of Technology & Science, Gwalior**.

* **Project Lead / Maintainer:** [YOUR_NAME](https://github.com/YOUR_GITHUB_HANDLE)
* **GitHub Repository:** [mits-chatbot](https://github.com/mits-gwalior/mits-chatbot)
* **Official Website:** [web.mitsgwalior.in](https://web.mitsgwalior.in)
* **Email:** [contact@mitsgwalior.in](mailto:contact@mitsgwalior.in)

<div align="center">
  <sub>Built with high-performance open-source AI technologies. Star ⭐ this repository if you find it helpful!</sub>
</div>
