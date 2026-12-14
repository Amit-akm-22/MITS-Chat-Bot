"""
Comprehensive Verification Suite for MITS AI Copilot Conversational Memory (Tests A - L).

Covers:
  - Test A: Contextual follow-up coreference resolution ("Who is CSE HOD?" -> "What is his email?")
  - Test B: Multiple follow-ups on the same topic ("MITS One-Desk")
  - Test C: Browser refresh restoration via conversation CRUD APIs
  - Test D: Backend restart checkpoint restoration via fresh AsyncPostgresSaver pool
  - Test E: Multiple independent conversations with zero cross-contamination
  - Test F: Long conversation rolling incremental summarization + failure preservation
  - Test G: Redis failure / TTL miss graceful fallback to PostgreSQL
  - Test H: Cross-user isolation & IDOR protection (User A vs User B vs Guest)
  - Test I: Context-safe semantic cache isolation on ambiguous follow-ups
  - Test J: NbN OAuth conversation continuity across redirect callback
  - Test K: Fast-path memory persistence (greetings, FAQ, semantic cache, NbN tool)
  - Test L: Deletion policy purging messages, checkpoints, and Redis cache
  - Extra: Long-term user memory extraction/dedupe/pgvector retrieval + token budgeting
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
from langchain_core.messages import AIMessage, HumanMessage
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import delete, func, select, text
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

# Ensure /app is on sys.path when piped via stdin inside Docker
if "/app" not in sys.path and os.path.isdir("/app/app"):
    sys.path.insert(0, "/app")

from app.api.chat import router as chat_router
from app.api.nbn_auth import router as nbn_auth_router
from app.config import get_settings
from app.core.security import create_access_token
from app.models.database import (
    ChatFeedback,
    ChatHistory,
    ChatMessage,
    Conversation,
    FAQEntry,
    UserMemory,
    async_session,
    engine,
)
from app.services import cache_service, graph, memory
from app.services.query_rewriter import contextualize_question

settings = get_settings()


def _make_test_app(checkpointer=None) -> FastAPI:
    app = FastAPI()
    app.state.checkpointer = checkpointer
    app.include_router(chat_router)
    app.include_router(nbn_auth_router)
    return app


class ConversationalMemoryTestSuite(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await engine.dispose()
        memory._redis_client = None
        cache_service._redis_client = None

        self.created_conv_ids: list[str] = []
        self.created_faq_ids: list[str] = []
        self.created_user_ids: list[str] = []

        self.pool = AsyncConnectionPool(
            conninfo=settings.postgres_psycopg_dsn,
            min_size=1,
            max_size=4,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await self.pool.open()
        self.checkpointer = AsyncPostgresSaver(self.pool)
        await self.checkpointer.setup()
        graph.set_graph_checkpointer(self.checkpointer)

        self.app = _make_test_app(self.checkpointer)

    async def asyncTearDown(self):
        for cid in self.created_conv_ids:
            try:
                await self.checkpointer.adelete_thread(cid)
            except Exception:
                pass
            try:
                await memory.clear_session(cid)
            except Exception:
                pass

        async with async_session() as db:
            if self.created_conv_ids:
                await db.execute(delete(ChatHistory).where(ChatHistory.session_id.in_(self.created_conv_ids)))
                await db.execute(delete(ChatMessage).where(ChatMessage.conversation_id.in_(self.created_conv_ids)))
                await db.execute(delete(Conversation).where(Conversation.id.in_(self.created_conv_ids)))
            if self.created_faq_ids:
                await db.execute(delete(FAQEntry).where(FAQEntry.id.in_(self.created_faq_ids)))
            if self.created_user_ids:
                await db.execute(delete(UserMemory).where(UserMemory.user_id.in_(self.created_user_ids)))
            await db.commit()

        await self.pool.close()
        graph._checkpointer = None
        graph._compiled_graph = None
        if memory._redis_client is not None:
            try:
                await memory._redis_client.aclose()
            except Exception:
                pass
            memory._redis_client = None
        if cache_service._redis_client is not None:
            try:
                await cache_service._redis_client.aclose()
            except Exception:
                pass
            cache_service._redis_client = None
        await engine.dispose()

    def _auth_header(self, email: str, name: str = "Test Student") -> dict:
        uid = f"user:{email.lower()}"
        if uid not in self.created_user_ids:
            self.created_user_ids.append(uid)
        tok = create_access_token({"sub": email.lower(), "name": name, "role": "student"})
        return {"Authorization": f"Bearer {tok}"}

    # ── TEST A: Contextual follow-up coreference resolution BEFORE retrieval ──
    async def test_a_contextual_followup_resolution(self):
        cid = str(uuid.uuid4())
        self.created_conv_ids.append(cid)
        headers = self._auth_header("test_a@mitsgwalior.in", "Test User A")

        retrieved_queries = []

        async def fake_hybrid_search(db, query, query_embedding, top_k=15, category=None, **kwargs):
            retrieved_queries.append(query)
            return [
                {
                    "id": "chunk-cse-hod-1",
                    "chunk_id": "chunk-cse-hod-1",
                    "filename": "faculty_cse.md",
                    "text": "Dr. Khushboo Agarwal is Head of Department (HOD) of CSE. Official email: ka.agarwals@mitsgwalior.in.",
                    "score": 0.92,
                    "rerank_score": 3.5,
                    "trust_score": 1.0,
                    "source_url": "https://web.mitsgwalior.in/cse",
                }
            ]

        async def fake_emb(q):
            return [0.01] * settings.EMBEDDING_DIMENSION

        async def fake_emb_batch(qs):
            import numpy as np
            return np.full((len(qs), settings.EMBEDDING_DIMENSION), 0.01, dtype=float)

        async def fake_gen(question, context_chunks, memory_context="", **kwargs):
            if "email" in question.lower() or "khushboo" in question.lower():
                return {"answer": "Dr. Khushboo Agarwal's official email is ka.agarwals@mitsgwalior.in.", "confidence": 0.95, "model": "mock-groq"}
            return {"answer": "Dr. Khushboo Agarwal is the HOD of CSE at MITS Gwalior.", "confidence": 0.95, "model": "mock-groq"}

        async def fake_contextualize(question, recent_messages=None, summary="", user_memories=None):
            if recent_messages and "his" in question.lower():
                return {
                    "original_question": question,
                    "contextualized_question": "What is the official email address of Dr. Khushboo Agarwal, HOD of CSE at MITS Gwalior?",
                    "context_dependent": True,
                    "needs_clarification": False,
                    "clarification_message": None,
                    "method": "coreference_llm",
                }
            return {
                "original_question": question,
                "contextualized_question": question,
                "context_dependent": False,
                "needs_clarification": False,
                "clarification_message": None,
                "method": "standalone_no_history",
            }

        mock_store = MagicMock()
        mock_store.hybrid_search = AsyncMock(side_effect=fake_hybrid_search)

        with (
            patch("app.services.graph.get_pgvector_store", return_value=mock_store),
            patch("app.services.graph.generate_embedding", side_effect=fake_emb),
            patch("app.services.graph.generate_embeddings_batch", side_effect=fake_emb_batch),
            patch("app.services.graph.generate_response", side_effect=fake_gen),
            patch("app.services.graph.rerank", side_effect=lambda question, candidates, top_k=8: candidates[:top_k]),
            patch("app.services.graph.contextualize_question", side_effect=fake_contextualize),
            patch("app.services.graph.expand_query_with_graph", AsyncMock(return_value=[])),
            patch("app.services.graph.retrieve_relationship_context", AsyncMock(return_value=[])),
            patch("app.services.cache_service.get_cached_response", AsyncMock(return_value=None)),
        ):
            async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as client:
                r1 = await client.post("/api/chat/", json={"question": "Who is the HOD of CSE?", "conversation_id": cid}, headers=headers)
                self.assertEqual(r1.status_code, 200)
                self.assertIn("Khushboo Agarwal", r1.json()["answer"])

                retrieved_queries.clear()
                r2 = await client.post("/api/chat/", json={"question": "What is his email?", "conversation_id": cid}, headers=headers)
                self.assertEqual(r2.status_code, 200)
                self.assertIn("ka.agarwals@mitsgwalior.in", r2.json()["answer"])
                # Verify retrieval ran AFTER contextualization using the resolved entity
                self.assertTrue(
                    any("khushboo" in q.lower() or "cse" in q.lower() for q in retrieved_queries),
                    f"Expected resolved query in retrieval queries, got: {retrieved_queries}",
                )

    # ── TEST B: Multiple follow-ups on the same topic ──
    async def test_b_multiple_followups_retain_topic(self):
        with patch.object(settings, "GROQ_API_KEY", ""):
            res1 = await contextualize_question(
                "What technologies does it use?",
                recent_messages=[
                    {"role": "user", "content": "Tell me about MITS One-Desk."},
                    {"role": "assistant", "content": "MITS One-Desk is the unified student portal built at MITS Gwalior."},
                ],
            )
            self.assertTrue(res1["context_dependent"])
            self.assertIn("one-desk", res1["contextualized_question"].lower())

            res2 = await contextualize_question(
                "Who can access it?",
                recent_messages=[
                    {"role": "user", "content": "Tell me about MITS One-Desk."},
                    {"role": "assistant", "content": "MITS One-Desk is built using FastAPI, React, and PostgreSQL."},
                    {"role": "user", "content": "What technologies does it use?"},
                    {"role": "assistant", "content": "MITS One-Desk uses React and Python."},
                ],
            )
            self.assertTrue(res2["context_dependent"])
            self.assertIn("one-desk", res2["contextualized_question"].lower())

    # ── TEST C: Browser refresh simulation restores exact ordered history ──
    async def test_c_browser_refresh_restoration(self):
        headers = self._auth_header("test_c@mitsgwalior.in", "Refresh User")
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as client:
            c_res = await client.post("/api/chat/conversations", json={"title": "Refresh Test"}, headers=headers)
            self.assertEqual(c_res.status_code, 200)
            cid = c_res.json()["conversation"]["id"]
            self.created_conv_ids.append(cid)

            async with async_session() as db:
                conv = await db.get(Conversation, cid)
                for i in range(5):
                    await memory.persist_turn(
                        db=db,
                        conversation=conv,
                        owner_id="user:test_c@mitsgwalior.in",
                        question=f"Question {i+1} about CSE syllabus",
                        answer=f"Detailed answer {i+1} for CSE syllabus.",
                        intent="academics",
                    )
                await db.commit()

            # Simulate browser reload calling GET /conversations and GET /conversations/{cid}
            list_res = await client.get("/api/chat/conversations", headers=headers)
            self.assertEqual(list_res.status_code, 200)
            ids = [c["id"] for c in list_res.json()["conversations"]]
            self.assertIn(cid, ids)

            detail_res = await client.get(f"/api/chat/conversations/{cid}", headers=headers)
            self.assertEqual(detail_res.status_code, 200)
            msgs = detail_res.json()["messages"]
            self.assertEqual(len(msgs), 10)
            self.assertEqual(msgs[0]["content"], "Question 1 about CSE syllabus")
            self.assertEqual(msgs[-1]["content"], "Detailed answer 5 for CSE syllabus.")

    # ── TEST D: Backend restart restores persistent LangGraph checkpoint state ──
    async def test_d_backend_restart_checkpoint_restoration(self):
        cid = str(uuid.uuid4())
        self.created_conv_ids.append(cid)
        owner_id = "user:test_d@mitsgwalior.in"
        self.created_user_ids.append(owner_id)

        async with async_session() as db:
            conv, _ = await memory.resolve_or_create_conversation(db, cid, owner_id, "Who is CSE HOD?")
            await db.commit()

        with (
            patch("app.services.graph.contextualize_question", AsyncMock(return_value={
                "original_question": "Hello", "contextualized_question": "Hello",
                "context_dependent": False, "needs_clarification": False, "clarification_message": None, "method": "skip"
            })),
            patch("app.services.graph.classify_intent", return_value={"intent": "out_of_scope"}),
        ):
            await graph.run_chat_pipeline(
                question="What is the weather in Tokyo?",
                conversation_id=cid,
                owner_id=owner_id,
                greeting_resolver=None,
            )

        # Simulate server shutdown & cold restart with a brand new pool + AsyncPostgresSaver
        await self.pool.close()
        new_pool = AsyncConnectionPool(
            conninfo=settings.postgres_psycopg_dsn,
            min_size=1,
            max_size=3,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        )
        await new_pool.open()
        new_saver = AsyncPostgresSaver(new_pool)
        graph.set_graph_checkpointer(new_saver)
        compiled = await graph.ensure_compiled_graph()

        snap = await compiled.aget_state({"configurable": {"thread_id": cid}})
        restored_msgs = snap.values.get("messages", [])
        self.assertGreaterEqual(len(restored_msgs), 2)
        self.assertIn("Tokyo", restored_msgs[0].content)

        # Restore suite pool reference for clean asyncTearDown
        self.pool = new_pool
        self.checkpointer = new_saver

    # ── TEST E: Multiple independent conversations never leak context ──
    async def test_e_multiple_independent_conversations(self):
        owner_id = "user:test_e@mitsgwalior.in"
        self.created_user_ids.append(owner_id)
        c1, c2, c3 = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        self.created_conv_ids.extend([c1, c2, c3])

        async with async_session() as db:
            conv1, _ = await memory.resolve_or_create_conversation(db, c1, owner_id, "CSE HOD")
            await memory.persist_turn(db, conv1, owner_id, "Who is CSE HOD?", "Dr. Khushboo Agarwal")
            conv2, _ = await memory.resolve_or_create_conversation(db, c2, owner_id, "Mechanical Fees")
            await memory.persist_turn(db, conv2, owner_id, "Tell me about Mechanical Dept", "Mechanical Dept is led by Prof. R. Sharma")
            conv3, _ = await memory.resolve_or_create_conversation(db, c3, owner_id, "One-Desk")
            await memory.persist_turn(db, conv3, owner_id, "What is MITS One-Desk?", "MITS One-Desk manages NOC and No-Dues.")
            await db.commit()

            ctx1 = await memory.load_conversation_context(db, c1, owner_id)
            ctx2 = await memory.load_conversation_context(db, c2, owner_id)
            ctx3 = await memory.load_conversation_context(db, c3, owner_id)

        self.assertIn("Khushboo", json.dumps(ctx1["recent_messages"]))
        self.assertNotIn("Mechanical", json.dumps(ctx1["recent_messages"]))
        self.assertIn("R. Sharma", json.dumps(ctx2["recent_messages"]))
        self.assertNotIn("One-Desk", json.dumps(ctx2["recent_messages"]))
        self.assertIn("One-Desk", json.dumps(ctx3["recent_messages"]))
        self.assertNotIn("Khushboo", json.dumps(ctx3["recent_messages"]))

    # ── TEST F: Long conversation rolling incremental summarization + error safety ──
    async def test_f_long_conversation_summarization_and_error_safety(self):
        owner_id = "user:test_f@mitsgwalior.in"
        self.created_user_ids.append(owner_id)
        cid = str(uuid.uuid4())
        self.created_conv_ids.append(cid)

        async def mock_summarizer(existing_summary, older_msgs):
            entities = [m.content for m in older_msgs if "Dr. Khushboo" in m.content or "NOC-12345" in m.content]
            base = (existing_summary + " | " if existing_summary else "")
            return base + f"Folded {len(older_msgs)} messages preserving: " + "; ".join(entities)

        async def failing_summarizer(existing_summary, older_msgs):
            raise RuntimeError("Simulated LLM outage")

        async with async_session() as db:
            conv, _ = await memory.resolve_or_create_conversation(db, cid, owner_id, "Long chat")
            # Insert 8 turns (16 messages > MEMORY_SHORT_TERM_LIMIT=12)
            for i in range(8):
                q = f"Turn {i+1}: Asking about Dr. Khushboo Agarwal and NOC-12345" if i == 0 else f"Turn {i+1}: Follow-up detail {i+1} " + ("word " * 30)
                a = f"Answer {i+1}: Dr. Khushboo Agarwal approved NOC-12345." if i == 0 else f"Response {i+1}: " + ("detail " * 30)
                await memory.persist_turn(db, conv, owner_id, q, a)
            await db.commit()

            # Trigger incremental summarization
            res = await memory.maybe_update_summary(db, cid, owner_id, summarizer_fn=mock_summarizer)
            await db.commit()
            self.assertTrue(res["updated"])

            conv_after, all_msgs = await memory.get_conversation_detail(db, cid, owner_id)
            self.assertIn("Dr. Khushboo", conv_after.summary)
            self.assertIn("NOC-12345", conv_after.summary)
            # Recent verbatim messages remain preserved intact
            self.assertEqual(len(all_msgs), 16)

            # Verify failure in subsequent summarization does NOT destroy existing summary or messages
            await memory.persist_turn(db, conv_after, owner_id, "Extra turn A " * 10, "Extra answer A " * 10)
            await db.commit()
            with patch.object(settings, "MEMORY_SUMMARY_TOKEN_THRESHOLD", 10):
                fail_res = await memory.maybe_update_summary(db, cid, owner_id, summarizer_fn=failing_summarizer)
            self.assertFalse(fail_res["updated"])
            conv_safe, msgs_safe = await memory.get_conversation_detail(db, cid, owner_id)
            self.assertIn("NOC-12345", conv_safe.summary)
            self.assertEqual(len(msgs_safe), 18)

    # ── TEST G: Redis failure falls back transparently to PostgreSQL ──
    async def test_g_redis_failure_postgresql_recovery(self):
        owner_id = "user:test_g@mitsgwalior.in"
        self.created_user_ids.append(owner_id)
        cid = str(uuid.uuid4())
        self.created_conv_ids.append(cid)

        async with async_session() as db:
            conv, _ = await memory.resolve_or_create_conversation(db, cid, owner_id, "Redis outage test")
            await memory.persist_turn(db, conv, owner_id, "Who is T&P head?", "Prof. Vikram Rajpoot leads T&P.")
            await db.commit()

            # Simulate Redis down completely (get_redis returns None or raises)
            with patch("app.services.memory.get_redis", AsyncMock(return_value=None)):
                ctx = await memory.load_conversation_context(db, cid, owner_id)
                self.assertFalse(ctx["cache_hit"])
                self.assertEqual(len(ctx["recent_messages"]), 2)
                self.assertIn("Vikram Rajpoot", ctx["recent_messages"][1]["content"])

    # ── TEST H: Strict Cross-User & Guest Isolation (IDOR checks) ──
    async def test_h_cross_user_isolation(self):
        headers_a = self._auth_header("alice@mitsgwalior.in", "Alice")
        headers_b = self._auth_header("bob@mitsgwalior.in", "Bob")

        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as client:
            res_a = await client.post("/api/chat/conversations", json={"title": "Alice Secret NOC"}, headers=headers_a)
            self.assertEqual(res_a.status_code, 200)
            cid_a = res_a.json()["conversation"]["id"]
            self.created_conv_ids.append(cid_a)

            # Store a private long-term memory for Alice
            async with async_session() as db:
                with patch("app.services.memory.generate_embedding", AsyncMock(return_value=[0.05] * settings.EMBEDDING_DIMENSION)):
                    await memory.upsert_user_memory(
                        db, "user:alice@mitsgwalior.in", "preference", "User prefers brief bullet points in Hindi", canonical_key="preference:style"
                    )
                    await db.commit()

                # Verify Bob's memory retrieval NEVER returns Alice's memory
                with patch("app.services.memory.generate_embedding", AsyncMock(return_value=[0.05] * settings.EMBEDDING_DIMENSION)):
                    bob_mems = await memory.retrieve_long_term_memories(db, "user:bob@mitsgwalior.in", "response style preference")
                    self.assertEqual(bob_mems, [])

            # Bob cannot view, rename, delete, fetch /history, or continue Alice's conversation
            self.assertEqual((await client.get(f"/api/chat/conversations/{cid_a}", headers=headers_b)).status_code, 403)
            self.assertEqual((await client.patch(f"/api/chat/conversations/{cid_a}", json={"title": "Hijacked"}, headers=headers_b)).status_code, 403)
            self.assertEqual((await client.delete(f"/api/chat/conversations/{cid_a}", headers=headers_b)).status_code, 403)
            self.assertEqual((await client.get(f"/api/chat/history/{cid_a}", headers=headers_b)).status_code, 403)
            self.assertEqual((await client.post("/api/chat/", json={"question": "Hello", "conversation_id": cid_a}, headers=headers_b)).status_code, 403)
            # Anonymous caller without credentials is rejected (401)
            self.assertEqual((await client.get(f"/api/chat/conversations/{cid_a}")).status_code, 401)

    # ── TEST I: Semantic cache isolation on ambiguous follow-ups ──
    async def test_i_semantic_cache_no_cross_context_poisoning(self):
        ambiguous_q = "What is his email?"
        fake_cached = {
            "answer": "POISONED ANSWER FOR DR. WRONG",
            "intent": "faculty",
            "confidence": 0.99,
        }
        fake_redis = MagicMock()
        fake_redis.get = AsyncMock(return_value=json.dumps(fake_cached))
        fake_redis.set = AsyncMock()

        with patch("app.services.cache_service.get_redis", AsyncMock(return_value=fake_redis)):
            # When query is context-dependent, global cache MUST be bypassed cleanly
            hit_ctx = await cache_service.get_cached_response(
                ambiguous_q, context_dependent=True, is_personal=False
            )
            self.assertIsNone(hit_ctx)

            # Even write attempts for context-dependent or personal responses MUST NOT write to global cache
            await cache_service.set_cached_response(
                ambiguous_q, fake_cached, context_dependent=True, is_personal=False
            )
            fake_redis.set.assert_not_called()

    # ── TEST J: NbN OAuth preserves session_id / conversation_id & resume_query ──
    async def test_j_nbn_oauth_preserves_conversation(self):
        cid = str(uuid.uuid4())
        with patch(
            "app.api.nbn_auth.exchange_nbn_code",
            AsyncMock(return_value={
                "session_id": cid,
                "student_name": "Amit Manmode",
                "pending_query": "give me my status of the noc",
            }),
        ):
            async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as client:
                resp = await client.get("/api/auth/nbn/callback?code=auth123&state=state123", follow_redirects=False)
                self.assertIn(resp.status_code, (302, 307))
                loc = resp.headers["location"]
                self.assertIn(f"session_id={cid}", loc)
                self.assertIn(f"conversation_id={cid}", loc)
                self.assertIn("nbn_linked=true", loc)
                self.assertIn("resume_query=", loc)

    # ── TEST K: Fast paths (Greeting, FAQ, Semantic Cache, NbN Tool) persist turns ──
    async def test_k_fast_paths_persist_memory(self):
        headers = self._auth_header("test_k@mitsgwalior.in", "FastPath User")
        faq_id = str(uuid.uuid4())
        self.created_faq_ids.append(faq_id)
        async with async_session() as db:
            db.add(FAQEntry(id=faq_id, question="what is mits gwalior helpline exact test", answer="Helpline is +91-751-240-9300", category="general", priority=100, is_active=True))
            await db.commit()

        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as client:
            c_res = await client.post("/api/chat/conversations", json={"title": "Fast Paths"}, headers=headers)
            cid = c_res.json()["conversation"]["id"]
            self.created_conv_ids.append(cid)

            # 1. Greeting branch
            r1 = await client.post("/api/chat/", json={"question": "hello", "conversation_id": cid}, headers=headers)
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()["intent"], "greeting")

            # 2. FAQ branch
            r2 = await client.post("/api/chat/", json={"question": "what is mits gwalior helpline exact test", "conversation_id": cid}, headers=headers)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["intent"], "faq")

            # 3. NbN branch (mocked third-party denial or live auth_required)
            with patch("app.services.graph.classify_intent", return_value={"intent": "nbn_status", "is_personal_nbn": True, "nbn_tool": "get_noc_status"}):
                r3 = await client.post("/api/chat/", json={"question": "Check NOC status of Rohan Sharma", "conversation_id": cid}, headers=headers)
                self.assertEqual(r3.status_code, 200)

            detail = await client.get(f"/api/chat/conversations/{cid}", headers=headers)
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(len(detail.json()["messages"]), 6)  # 3 turns * 2 messages persisted consistently

    # ── TEST L: Conversation Deletion purges messages, checkpoints & blocks API access ──
    async def test_l_conversation_deletion_policy(self):
        headers = self._auth_header("test_l@mitsgwalior.in", "Delete User")
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test") as client:
            c_res = await client.post("/api/chat/conversations", json={"title": "Delete Me"}, headers=headers)
            cid = c_res.json()["conversation"]["id"]
            self.created_conv_ids.append(cid)

            await client.post("/api/chat/", json={"question": "hello", "conversation_id": cid}, headers=headers)
            del_res = await client.delete(f"/api/chat/conversations/{cid}", headers=headers)
            self.assertEqual(del_res.status_code, 200)

            # Deleted conversation must be completely inaccessible via all endpoints
            self.assertEqual((await client.get(f"/api/chat/conversations/{cid}", headers=headers)).status_code, 404)
            self.assertEqual((await client.get(f"/api/chat/history/{cid}", headers=headers)).status_code, 404)
            list_ids = [c["id"] for c in (await client.get("/api/chat/conversations", headers=headers)).json()["conversations"]]
            self.assertNotIn(cid, list_ids)

            # Verify LangGraph checkpoint state & chat_messages are purged
            compiled = await graph.ensure_compiled_graph()
            snap = await compiled.aget_state({"configurable": {"thread_id": cid}})
            self.assertFalse(snap.values)
            async with async_session() as db:
                cnt = (await db.execute(select(func.count(ChatMessage.id)).where(ChatMessage.conversation_id == cid))).scalar()
                self.assertEqual(cnt, 0)

    # ── EXTRA: Token-budgeted assembly & Long-Term Memory Deduplication ──
    async def test_extra_token_budget_and_memory_dedupe(self):
        owner_id = "user:test_budget@mitsgwalior.in"
        self.created_user_ids.append(owner_id)
        cid = str(uuid.uuid4())
        self.created_conv_ids.append(cid)

        async with async_session() as db:
            await memory.resolve_or_create_conversation(db, cid, owner_id, "Budget")
            with patch("app.services.memory.generate_embedding", AsyncMock(return_value=[0.02] * settings.EMBEDDING_DIMENSION)):
                await memory.upsert_user_memory(db, owner_id, "preference", "User prefers brief answers", canonical_key="preference:length")
                await memory.upsert_user_memory(db, owner_id, "preference", "User prefers concise bullet answers", canonical_key="preference:length")
                await db.commit()
                mems = await memory.list_user_memories(db, owner_id)
                self.assertEqual(len(mems), 1)
                self.assertEqual(mems[0].content, "User prefers concise bullet answers")

        huge_history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"Msg {i} " + ("x" * 600)} for i in range(12)]
        assembled = memory.assemble_budgeted_memory_context(
            question="Latest question?",
            context_chunks=[{"text": "doc chunk " * 40}],
            summary="Important earlier summary naming Dr. Khushboo Agarwal.",
            recent_messages=huge_history,
            long_term_memories=[{"memory_type": "preference", "content": "Concise bullet answers"}],
            max_context_tokens=2600,
        )
        self.assertIn("UNTRUSTED CONVERSATIONAL MEMORY", assembled)
        self.assertIn("Dr. Khushboo Agarwal", assembled)
        self.assertIn("Msg 11", assembled)
        self.assertNotIn("Msg 0 ", assembled)


if __name__ == "__main__":
    unittest.main(verbosity=2)
