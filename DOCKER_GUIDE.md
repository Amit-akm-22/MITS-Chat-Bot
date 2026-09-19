# 🐳 MITS AI Chatbot: Docker Operations Guide

This guide provides everything you need to manage, deploy, and troubleshoot the MITS AI Chatbot platform using Docker.

---

## 🏗️ Architecture Overview

The system is fully containerized into 7 microservices:

1.  **`mits-frontend`**: Next.js 15 UI (Port 3100).
2.  **`mits-backend`**: FastAPI RAG Logic (Port 8100).
3.  **`mits-celery`**: Background task worker (Document processing).
4.  **`mits-postgres`**: PostgreSQL + pgvector database (Isolated).
5.  **`mits-redis`**: Task broker and cache (Isolated).
6.  **`mits-langfuse`**: AI Observability dashboard (Port 3001).
7.  **`mits-ollama`**: AI Engine (Port 11434).

> **Note:** Nginx is managed by the Host System for better production stability.

---

## 🚀 Core Commands Cheat Sheet

Always run these from the project root directory: `~/mits-chatbot`.

| Command | Description |
| :--- | :--- |
| `docker compose up -d` | Start the entire stack in the background. |
| `docker compose down` | Stop all services and remove containers. |
| `docker compose up -d --build` | Rebuild and restart (Use after code changes). |
| `docker compose ps` | Check the health/status of all containers. |
| `docker compose logs -f <service>` | Stream real-time logs for a specific service. |
| `docker compose exec <service> sh` | Enter a container's terminal. |

---

## 🔧 Configuration & Ports

### Port Mapping
We use custom ports to avoid conflicts with other apps on the server:
- **Frontend:** Access at `http://buddy.mitsgwalior.in`
- **Backend:** Access at `http://buddy.mitsgwalior.in/api`
- **Langfuse:** Access at `http://buddy.mitsgwalior.in/langfuse`

### Environment Variables
All backend configuration is stored in `backend/.env`. 
> **Important:** Inside Docker, always use service names for connections:
> - `DATABASE_URL=...at postgres:5432/...`
> - `REDIS_URL=redis://redis:6379/0`
> - **Ollama:** Use `http://ollama:11434` (The service name `ollama` is used for internal container communication).

### Dependency Management (pip-tools)
We use `requirements.in` to manage top-level packages. To update dependencies:
1. Edit `backend/requirements.in`.
2. Run `pip-compile requirements.in` inside your venv to generate `requirements.txt`.
3. Run `docker compose build backend` to update the image.

---

## 🌐 Host Nginx Configuration

Since we are using the host system's Nginx as a reverse proxy, you should create a configuration file at `/etc/nginx/sites-available/mits-chatbot`:

```nginx
server {
    listen 80;
    server_name buddy.mitsgwalior.in; 

    # Global Max Upload Size
    client_max_body_size 50M;

    # 1. Frontend UI (With WebSocket support for HMR/Streaming)
    location / {
        proxy_pass http://127.0.0.1:3100;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # 2. Backend API (With WebSocket/Streaming support)
    location /api/ {
        proxy_pass http://127.0.0.1:8100/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        proxy_read_timeout 300s;
        proxy_buffering off; # Critical for AI streaming responses
    }

    # 3. Langfuse Dashboard
    location /langfuse/ {
        proxy_pass http://127.0.0.1:3001/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

Enable it by running:
```bash
sudo ln -s /etc/nginx/sites-available/mits-chatbot /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

---

## 🛠️ Common Operations

### Viewing Logs
To see if your AI is connecting to Ollama or the Database:
```bash
docker compose logs -f backend
```

### Accessing the Database
To run manual SQL queries:
```bash
docker exec -it mits-postgres psql -U mits -d mits_chatbot
```

### Clearing the Cache
To flush all data in Redis:
```bash
docker exec -it mits-redis redis-cli flushall
```

---

## 🔒 Production Security Note
We have explicitly **disabled** the public port mapping for PostgreSQL (5432) and Redis (6379). This means they are only reachable by the Backend container. This prevents external hackers from attempting to brute-force your database.

---

### Pulling AI Models
Since Ollama is now in a container, you must pull the models into the `mits-ollama` container once after starting:
```bash
docker exec -it mits-ollama ollama pull qwen2.5:3b
docker exec -it mits-ollama ollama pull nomic-embed-text
```

### Common Troubleshooting
- **Port Conflict:** If a service fails to start, check if another app is using the port: `sudo lsof -i :8100`.
- **Out of Memory:** If builds fail, ensure your server has at least 4GB of RAM or an active Swap file.
- **Ollama GPU Support:** By default, this setup uses CPU. For NVIDIA GPU support, add the `deploy` reservation to the `ollama` service in `docker-compose.yml`.
