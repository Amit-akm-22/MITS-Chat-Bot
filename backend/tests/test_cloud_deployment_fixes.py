"""
Regression & verification tests for Render (backend) + Vercel (frontend) cloud fixes.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select

if "/app" not in sys.path and os.path.isdir("/app/app"):
    sys.path.insert(0, "/app")

from app.api.health import router as health_router
from app.main import app as main_app
from app.models.database import Document, DocumentChunk, async_session, engine
from app.services import embeddings, graph, ingestion_pipeline
from app.services.pgvector_store import get_pgvector_store


class CloudDeploymentFixesSuite(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await engine.dispose()
        embeddings._ollama_down_until = 0.0
        self.created_doc_ids: list[str] = []

    async def asyncTearDown(self):
        if self.created_doc_ids:
            async with async_session() as db:
                await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_(self.created_doc_ids)))
                await db.execute(delete(Document).where(Document.id.in_(self.created_doc_ids)))
                await db.commit()
        embeddings._ollama_down_until = 0.0
        await engine.dispose()

    async def test_cors_allows_vercel_origin_and_custom_headers(self):
        async with AsyncClient(transport=ASGITransport(app=main_app), base_url="http://test") as client:
            resp = await client.options(
                "/api/chat/stream",
                headers={
                    "Origin": "https://mits-chatbot-preview.vercel.app",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type,authorization,x-guest-token",
                },
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get("access-control-allow-origin"), "https://mits-chatbot-preview.vercel.app")
            self.assertEqual(resp.headers.get("access-control-allow-credentials"), "true")
            expose = resp.headers.get("access-control-expose-headers", "").lower()
            self.assertIn("x-guest-token", expose)

    async def test_https_cookie_flags_for_cross_domain_vercel_render(self):
        async with AsyncClient(transport=ASGITransport(app=main_app), base_url="http://test") as client:
            resp = await client.post(
                "/api/chat/conversations",
                json={"title": "Cross Site Cookie"},
                headers={"X-Forwarded-Proto": "https"},
            )
            self.assertEqual(resp.status_code, 200)
            set_cookie = resp.headers.get("set-cookie", "")
            self.assertIn("Secure", set_cookie)
            self.assertIn("SameSite=none", set_cookie)
            cid = resp.json()["conversation"]["id"]
            gtok = resp.json()["guest_token"]
            await client.delete(f"/api/chat/conversations/{cid}", headers={"X-Guest-Token": gtok})

    async def test_embeddings_cooldown_and_keyword_hybrid_search_without_ollama(self):
        doc_id = str(uuid.uuid4())
        self.created_doc_ids.append(doc_id)
        async with async_session() as db:
            db.add(Document(
                id=doc_id,
                filename="cloud_test_btech_fees.md",
                file_type="md",
                file_size=120,
                chunk_count=1,
                category="fees",
                source_url="test_cloud",
                status="indexed",
            ))
            store = get_pgvector_store()
            # Index chunk with embeddings=None (just like fresh Render seeding without Ollama)
            await store.add_chunks(
                db,
                ["The B.Tech annual tuition fee at MITS Gwalior is INR 1,10,000 per year."],
                None,
                [{
                    "document_id": doc_id,
                    "filename": "cloud_test_btech_fees.md",
                    "chunk_index": 0,
                    "category": "fees",
                    "source_url": "test_cloud",
                    "trust_score": 1.0,
                    "source_type": "golden_knowledge",
                }],
            )
            await db.commit()

            # Simulate Ollama unreachable ConnectError
            with patch("app.services.embeddings.httpx.AsyncClient") as mock_http:
                mock_client = AsyncMock()
                mock_client.post.side_effect = httpx.ConnectError("Connection refused")
                mock_http.return_value.__aenter__.return_value = mock_client

                with self.assertRaises(httpx.ConnectError):
                    await embeddings.generate_embedding("btech fees")
                # Second call must fail immediately via cooldown circuit-breaker without calling HTTP again
                with self.assertRaises(ConnectionError):
                    await embeddings.generate_embedding("btech fees")
                self.assertEqual(mock_client.post.call_count, 1)

            # Verify hybrid_search with query_embedding=None still returns relevant chunks!
            hits = await store.hybrid_search(db, "btech tuition fee annual", query_embedding=None, top_k=5)
            self.assertTrue(any("1,10,000" in h["text"] for h in hits), f"Expected fee chunk in keyword fallback hits: {hits}")

    async def test_health_endpoint_no_import_error(self):
        test_app = FastAPI()
        test_app.include_router(health_router)
        with (
            patch("app.services.llm_service.check_ollama_health", AsyncMock(return_value=True)),
            patch("app.services.memory.get_redis", AsyncMock(return_value=None)),
        ):
            async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
                resp = await client.get("/api/health/")
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertNotIn("_get_redis", json.dumps(data))


if __name__ == "__main__":
    unittest.main(verbosity=2)
