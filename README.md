<div align="center">

<!-- Animated 3D Hero Banner -->
<img src="./.github/assets/hero-banner.svg" alt="MITS AI Copilot Banner" width="100%" />

<!-- Smooth Animated Tagline Transition -->
<img src="./.github/assets/typing-tag.svg" alt="MITS AI Copilot Highlights" width="100%" />

<p>
  <a href="https://nextjs.org/"><img src="https://img.shields.io/badge/Next.js_16-0f172a?style=for-the-badge&logo=next.js&logoColor=38bdf8" alt="Next.js 16" /></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0f172a?style=for-the-badge&logo=fastapi&logoColor=2dd4bf" alt="FastAPI" /></a>
  <a href="https://github.com/pgvector/pgvector"><img src="https://img.shields.io/badge/pgvector-HNSW-0f172a?style=for-the-badge&logo=postgresql&logoColor=60a5fa" alt="pgvector" /></a>
  <a href="https://langchain-ai.github.io/langgraph/"><img src="https://img.shields.io/badge/LangGraph-Agentic-0f172a?style=for-the-badge&logo=langchain&logoColor=c084fc" alt="LangGraph" /></a>
  <a href="https://www.docker.com/"><img src="https://img.shields.io/badge/Docker-Compose-0f172a?style=for-the-badge&logo=docker&logoColor=38bdf8" alt="Docker" /></a>
  <img src="https://img.shields.io/badge/License-MIT-0f172a?style=for-the-badge&logo=opensourceinitiative&logoColor=10b981" alt="MIT License" />
</p>

<p>
  <a href="#-core-capabilities">Features</a> •
  <a href="#-live-demo--ui">Demo &amp; UI</a> •
  <a href="#-animated-architecture">Architecture</a> •
  <a href="#-tech-stack">Tech Stack</a> •
  <a href="#-quickstart">Quickstart</a>
</p>

</div>

<img src="./.github/assets/divider.svg" alt="" width="100%" />

## ✨ Overview

**MITS AI Copilot** is a production-grade RAG assistant for **Madhav Institute of Technology & Science (MITS Gwalior)**. It unifies scattered circulars, faculty directories, and live student services into instant, cited, hallucination-guarded answers.

<img src="./.github/assets/divider.svg" alt="" width="100%" />

## 🚀 Core Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="./.github/assets/icon-3d-search.svg" align="left" width="50" alt="3D Search Cube" />
      <b>5-Signal Hybrid RAG</b><br/>
      <sub>Fuses <code>pgvector</code> HNSW, BM25 (<code>tsvector</code>), metadata, exact person search, and <b>RRF</b> + Cross-Encoder reranking (<code>MiniLM-L-6-v2</code>).</sub>
    </td>
    <td width="50%" valign="top">
      <img src="./.github/assets/icon-3d-speed.svg" align="left" width="50" alt="3D Speed Core" />
      <b>Dual-Model Ultra-Fast LLM</b><br/>
      <sub>Routes routine queries to Groq <code>Qwen 27B</code> (~300ms SSE) and escalates complex reasoning to <code>GPT-OSS 120B</code>, with Ollama fallback.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="./.github/assets/icon-3d-shield.svg" align="left" width="50" alt="3D Portal Shield" />
      <b>Live NbN Portal + Guardrails</b><br/>
      <sub>Secure <b>OAuth 2.0 PKCE</b> integration for live No-Dues, NOC &amp; Bonafide checks, protected by regex contact &amp; injection guards.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="./.github/assets/icon-3d-graph.svg" align="left" width="50" alt="3D Knowledge Graph" />
      <b>Knowledge Graph &amp; RAGAS</b><br/>
      <sub>PostgreSQL entity-relationship graph (<code>pg_trgm</code>) + Redis semantic cache + automated <b>RAGAS</b> CI quality gates &amp; Langfuse tracing.</sub>
    </td>
  </tr>
</table>

<img src="./.github/assets/divider.svg" alt="" width="100%" />

## 🎬 Live Demo & UI

<div align="center">

<img src="YOUR_DEMO_GIF_URL" alt="MITS AI Copilot Interactive Demo" width="90%" />

<br/><br/>

| Student Copilot UI | NbN Portal OAuth |
| :---: | :---: |
| <img src="YOUR_HOMEPAGE_IMAGE_URL" alt="Chat UI" width="100%" /> | <img src="YOUR_STUDENT_PORTAL_IMAGE_URL" alt="Student Portal" width="100%" /> |

| Admin Analytics & RAGAS | Campus Knowledge Graph |
| :---: | :---: |
| <img src="YOUR_ADMIN_DASHBOARD_IMAGE_URL" alt="Admin Dashboard" width="100%" /> | <img src="YOUR_KNOWLEDGE_GRAPH_IMAGE_URL" alt="Knowledge Graph" width="100%" /> |

</div>

<img src="./.github/assets/divider.svg" alt="" width="100%" />

## 🧠 Animated Architecture

<div align="center">
  <img src="./.github/assets/pipeline-flow.svg" alt="Animated Hybrid RAG Pipeline" width="100%" />
</div>

<img src="./.github/assets/divider.svg" alt="" width="100%" />

## 🛠️ Tech Stack

<div align="center">

<a href="https://skillicons.dev">
  <img src="https://skillicons.dev/icons?i=nextjs,react,ts,tailwind,fastapi,py,postgres,redis,docker,nginx,githubactions&theme=dark" alt="Tech Stack" />
</a>

<br/><br/>

`LangGraph` • `pgvector (HNSW)` • `Groq API` • `Ollama (nomic-embed-text)` • `MiniLM Cross-Encoder` • `Crawl4AI` • `Celery` • `RAGAS` • `Langfuse`

</div>

<img src="./.github/assets/divider.svg" alt="" width="100%" />

## ⚡ Quickstart

### 🐳 Run with Docker Compose *(Recommended)*

```bash
git clone https://github.com/Amit-akm-22/MITS-Chat-Bot.git
cd MITS-Chat-Bot
cp backend/.env.example backend/.env
# Add your GROQ_API_KEY and ADMIN_PASSWORD in backend/.env
docker compose up -d --build
docker exec -it mits-ollama ollama pull nomic-embed-text
docker compose restart backend celery-worker
```

| Service | URL |
| :--- | :--- |
| **Frontend UI** | `http://localhost:3100` |
| **FastAPI Swagger** | `http://localhost:8100/docs` |
| **Langfuse Tracing** | `http://localhost:3001` |

<details>
<summary><b>💻 Local Dev Setup &amp; Environment Variables</b> (Click to expand)</summary>

**Backend (`Python 3.11+`):**
```bash
cd backend && python -m venv venv && source venv/bin/activate
pip install -r requirements.txt && cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8100 --reload
```

**Frontend (`Node 20+`):**
```bash
cd frontend-v2 && npm install && npm run dev
```

**Core `.env` keys (`backend/.env`):**
```ini
DATABASE_URL=postgresql+asyncpg://mits:mits_password@localhost:5433/mits_chatbot
REDIS_URL=redis://localhost:6379/0
GROQ_API_KEY=your_groq_api_key
OLLAMA_BASE_URL=http://localhost:11434
EMBEDDING_MODEL=nomic-embed-text
SECRET_KEY=your_jwt_secret
NBN_CLIENT_ID=your_nbn_client_id
NBN_CLIENT_SECRET=your_nbn_client_secret
```

</details>

<details>
<summary><b>📁 Project Structure</b> (Click to expand)</summary>

```text
MITS-Chat-Bot/
├── backend/app/
│   ├── api/            # chat, admin, graph_admin, nbn_auth, ragas_admin, health
│   ├── core/           # JWT security, rate limiter, prompt-injection & hallucination guard
│   ├── models/         # SQLAlchemy + pgvector HNSW/GIN schemas
│   └── services/       # LangGraph, pgvector RRF, reranker, Groq/Ollama, Crawl4AI, NbN PKCE
├── frontend-v2/src/    # Next.js 16 App Router UI + Admin/RAGAS/Graph dashboards
├── data/               # Golden knowledge, department docs & RAGAS benchmark JSON
└── docker-compose.yml  # Postgres+pgvector, Redis, FastAPI, Celery, Langfuse, Ollama, Next.js
```

</details>

<img src="./.github/assets/divider.svg" alt="" width="100%" />

## 👨‍💻 Author & Contributing

Contributions are always welcome — fork the repo, create a feature branch, and open a Pull Request!

**Maintainer:** [Amit Manmode](https://github.com/Amit-akm-22) • **MITS Gwalior** • [LinkedIn](YOUR_LINKEDIN_URL)  
**Core Contributors:** [Unnati Jadon](https://github.com/Unnati1007) *(Closed-Loop RL Feedback, Nightly Auto-Crawler, Security Hardening & Admin UI)*

<br/>

<div align="center">
  <img src="./.github/assets/footer-wave.svg" alt="Footer Wave" width="100%" />
</div>
