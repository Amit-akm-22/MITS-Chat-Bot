"""
Unit tests verifying generate_response_stream strips <think>...</think>
before emitting answer tokens so the UI never flashes think text and resets.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services import llm_service


class _MockDeltaStream:
    def __init__(self, pieces):
        self._pieces = list(pieces)

    def __aiter__(self):
        self._idx = 0
        return self

    async def __anext__(self):
        if self._idx >= len(self._pieces):
            raise StopAsyncIteration
        piece = self._pieces[self._idx]
        self._idx += 1
        return SimpleNamespace(
            choices=[SimpleNamespace(delta=SimpleNamespace(content=piece))]
        )


class TestStreamThinkFilter(unittest.IsolatedAsyncioTestCase):
    async def test_think_tag_across_chunks_does_not_leak_before_json_answer(self):
        raw_payload = (
            "<think>Let me carefully check all verified MITS placement records and faculty details "
            "before formatting JSON output.</think>\n"
            '{"answer": "MITS Gwalior reported 690 offers.\\nTop recruiters include TCS.", "confidence": 0.92}'
        )
        # Split into small chunks like real SSE token streaming
        pieces = [raw_payload[i : i + 5] for i in range(0, len(raw_payload), 5)]

        async def _mock_create(**kwargs):
            return _MockDeltaStream(pieces)

        chunks_ctx = [{"filename": "placements.md", "text": "690 offers", "trust_score": 1.0}]
        emitted = []
        with patch.object(llm_service._groq_client.chat.completions, "create", side_effect=_mock_create), \
             patch.object(llm_service.settings, "GROQ_API_KEY", "test-key"):
            async for tok in llm_service.generate_response_stream("placements", chunks_ctx):
                emitted.append(tok)

        joined = "".join(emitted)
        self.assertNotIn("<think>", joined)
        self.assertNotIn("</think>", joined)
        self.assertNotIn('"answer"', joined)
        self.assertIn("MITS Gwalior reported 690 offers.", joined)
        self.assertIn("Top recruiters include TCS.", joined)


if __name__ == "__main__":
    unittest.main()
