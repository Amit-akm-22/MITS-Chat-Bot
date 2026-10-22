"""
Query Rewriter — expands and clarifies student questions before retrieval.

[SWITCHED FROM OLLAMA → GROQ]
Originally used a locally-running Qwen2.5:3b Ollama model to rewrite queries.
Now uses Groq Cloud API (qwen/qwen3.8-27b) for the same task.

To revert to Ollama:
  1. Uncomment the [OLLAMA — DISABLED] sections below
  2. Comment out the [GROQ] sections
  3. Restore OLLAMA_* vars in .env

Example rewrite:
  "placement for ai branch" → "placement eligibility criteria for IoT & AI branch at MITS Gwalior"
"""

import logging
import json

# [GROQ] Import the module-level Groq client (shared with llm_service.py)
# We import it lazily here to avoid circular imports at module load.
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
    Rewrite a student query for better retrieval using Groq (llama-3.1-8b-instant).
    Falls back to the original question if rewriting fails.

    [OLLAMA — DISABLED]
    Original implementation used httpx to POST to {OLLAMA_BASE_URL}/api/generate
    with model=qwen2.5:3b and stream=False. Response came from response.json()["response"].
    The code below replaces that with an equivalent Groq API call.
    """
    # Only skip rewriting for very long queries that are already specific
    if len(question) > 250:
        return question

    prompt = REWRITE_PROMPT.format(intent=intent, question=question)

    # ── [OLLAMA — DISABLED] Query rewrite via Ollama ─────────────────────────
    # async with httpx.AsyncClient(timeout=15) as client:
    #     response = await client.post(
    #         f"{settings.OLLAMA_BASE_URL}/api/generate",
    #         json={
    #             "model": settings.OLLAMA_MODEL,  # qwen2.5:3b
    #             "prompt": prompt,
    #             "stream": False,
    #             "options": {"temperature": 0.1, "num_predict": 100, "num_ctx": 1024},
    #         },
    #     )
    #     response.raise_for_status()
    #     rewritten = response.json().get("response", "").strip()
    # ──────────────────────────────────────────────────────────────────────────

    try:
        # [GROQ] Query rewrite via Groq Cloud API
        from app.services.llm_service import _groq_client  # shared client instance
        completion = await _groq_client.chat.completions.create(
            model=settings.GROQ_MODEL,   # llama-3.1-8b-instant (fast)
            messages=[
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,    # Very low → deterministic keyword expansion
            max_tokens=100,     # Only need the rewritten query, keep it short
        )
        rewritten = completion.choices[0].message.content.strip()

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
    """
    Generate 3 variations of a query for multi-query RAG retrieval.

    [OLLAMA — DISABLED]
    Original: httpx POST to {OLLAMA_BASE_URL}/api/generate with qwen2.5:3b.
    Replaced with Groq API call below.
    """
    prompt = MULTI_QUERY_PROMPT.format(question=question)
    try:
        # ── [OLLAMA — DISABLED] Multi-query generation via Ollama ────────────
        # async with httpx.AsyncClient(timeout=15) as client:
        #     response = await client.post(
        #         f"{settings.OLLAMA_BASE_URL}/api/generate",
        #         json={
        #             "model": settings.OLLAMA_MODEL,
        #             "prompt": prompt,
        #             "stream": False,
        #             "options": {"temperature": 0.4, "num_predict": 200},
        #         },
        #     )
        #     response.raise_for_status()
        #     text = response.json().get("response", "").strip()
        # ──────────────────────────────────────────────────────────────────────

        # [GROQ] Multi-query generation via Groq Cloud API
        from app.services.llm_service import _groq_client
        completion = await _groq_client.chat.completions.create(
            model=settings.GROQ_MODEL,   # llama-3.1-8b-instant
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,   # Slightly higher for query diversity
            max_tokens=200,
        )
        text = completion.choices[0].message.content.strip()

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
