"""Tests for Fix 1: clarification loop guard and embedding failure handling."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.llm_service import _build_clarification_fallback
from app.services.embeddings import generate_embeddings_batch


def test_clarification_triggers_for_vague_fee_query():
    res = _build_clarification_fallback("fees")
    assert "could you clarify" in res.lower()
    assert "b.tech fees?" in res.lower()


def test_clarification_does_not_loop_when_programme_specified():
    for q in ("B.Tech fees", "Ph.D. fees", "M.Tech fees", "MBA fees"):
        res = _build_clarification_fallback(q)
        assert "could you clarify" not in res.lower()
        assert "don't currently have verified records" in res.lower()


def test_clarification_does_not_loop_when_already_asked_in_memory():
    mem = "Assistant: Could you clarify which programme you're asking about?"
    res = _build_clarification_fallback("fees", memory_context=mem)
    assert "could you clarify" not in res.lower()
    assert "don't currently have verified records" in res.lower()


@pytest.mark.asyncio
async def test_generate_embeddings_batch_raises_instead_of_zero_vector():
    with patch("app.services.embeddings.generate_embedding", new=AsyncMock(side_effect=RuntimeError("ollama down"))):
        with pytest.raises(RuntimeError, match="Embedding generation failed"):
            await generate_embeddings_batch(["sample chunk"], retries=0)
