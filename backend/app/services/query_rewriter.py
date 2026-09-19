"""
Query Rewriter — expands and clarifies student questions before retrieval.

Uses Qwen 3B to rewrite vague/informal queries into precise, retrieval-optimized form.
Example: "placement for ai branch" → "placement eligibility criteria for IoT & AI branch at MITS Gwalior"
"""

import logging
import httpx
import json

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

REWRITE_PROMPT = """You are a search query optimizer for MITS Gwalior (Madhav Institute of Technology & Science).

Rewrite the student's question to be a rich, specific search query:
- If the question is vague (1-3 words), expand it with relevant MITS context
- Expand abbreviations: CSE → Computer Science Engineering, IoT → Internet of Things AI, ECE → Electronics Communication
- Always include "MITS Gwalior" if not already present
- Include specific keywords relevant to the topic
- Output ONLY the rewritten query on a single line, nothing else

Examples:
  'mits' → 'Madhav Institute of Technology Science MITS Gwalior history overview establishment'
  'library' → 'MITS Gwalior central library books digital resources reading room'
  'placement' → 'MITS Gwalior placement statistics package companies 2024 campus hiring'
  'fees' → 'MITS Gwalior fee structure tuition charges semester annual'
  'hostel' → 'MITS Gwalior hostel accommodation boys girls warden facilities'

Category: {intent}
Original question: {question}
Rewritten query:"""


async def rewrite_query(question: str, intent: str) -> str:
    """
    Rewrite a student query for better retrieval using Qwen 3B.
    Falls back to original question if rewriting fails.
    Now handles short queries (1-3 words) which benefit most from expansion.
    """
    # Only skip rewriting for very long queries that are already specific
    if len(question) > 250:
        return question

    prompt = REWRITE_PROMPT.format(intent=intent, question=question)

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": settings.OLLAMA_MODEL,  # Qwen 3B (fast)
                    "prompt": prompt,
                    "stream": False,
                    "options": {
                        "temperature": 0.1,
                        "num_predict": 100,
                        "num_ctx": 1024,
                    },
                },
            )
            response.raise_for_status()
            rewritten = response.json().get("response", "").strip()

            # Validate: rewritten should be non-empty and not too different
            if rewritten and 5 < len(rewritten) < 500:
                logger.debug(f"Query rewritten: '{question}' → '{rewritten}'")
                return rewritten
            else:
                return question

    except Exception as e:
        logger.warning(f"Query rewriting failed, using original: {e}")
        return question

MULTI_QUERY_PROMPT = """You are an AI search assistant for MITS Gwalior.
Your task is to generate 3 distinct variations of the user's search query to maximize recall in a vector database.
The queries should cover different angles, synonyms, and related concepts.

Format the output as a valid JSON array of strings:
["variation 1", "variation 2", "variation 3"]

Original question: {question}
JSON Array:"""

async def generate_multi_queries(question: str) -> list[str]:
    """Generate 3 variations of a query for multi-query RAG retrieval."""
    prompt = MULTI_QUERY_PROMPT.format(question=question)
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    # Do NOT force format:json — the prompt asks for a JSON array,
                    # but format:json forces a dict which breaks json.loads(array)
                    "options": {
                        "temperature": 0.4,
                        "num_predict": 200,
                    },
                },
            )
            response.raise_for_status()
            text = response.json().get("response", "").strip()

            # Extract JSON array from the response (handle wrapping like {"queries": [...]})
            import re
            array_match = re.search(r'\[.*?\]', text, re.DOTALL)
            if array_match:
                text = array_match.group(0)

            queries = json.loads(text)
            if isinstance(queries, list) and len(queries) > 0:
                return [question] + [q for q in queries if isinstance(q, str)][:3]
            # Handle dict wrapper: {"queries": [...]}
            if isinstance(queries, dict):
                for v in queries.values():
                    if isinstance(v, list) and v:
                        return [question] + [q for q in v if isinstance(q, str)][:3]
    except Exception as e:
        logger.warning(f"Multi-query generation failed: {e}")

    return [question]
