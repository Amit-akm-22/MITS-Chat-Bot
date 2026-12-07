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

    # ── Skip LLM rewriting for person-name queries ───────────────────
    # Rewriting "nishant jain" to a generic MITS expansion hurts retrieval:
    # the embedding gets pulled toward MITS/faculty concepts while the person_search
    # ILIKE already guarantees exact-name matches. Return the name as-is.
    _skip_words = {
        "mits", "gwalior", "department", "dept", "course", "fee", "hostel",
        "placement", "admission", "scholarship", "campus", "head", "hod",
        "lab", "library", "exam", "syllabus", "club", "sports", "bus",
        "faculty", "faculties", "student", "college", "university",
        "what", "who", "how", "where", "when", "why", "which", "tell",
        "explain", "describe", "list", "show", "give", "can", "does", "is",
        "are", "do", "about", "professor", "sir", "madam", "doctor", "dr", "prof",
    }
    _words = question.strip().lower().split()
    if 1 <= len(_words) <= 3 and all(w.isalpha() and w not in _skip_words for w in _words):
        logger.debug(f"Person-name query detected — skipping rewrite: '{question}'")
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


# ── Local keyword synonym map (no API tokens consumed) ────────────────────
_SYNONYM_MAP: dict[str, list[str]] = {
    "fee": ["fees", "fee structure", "tuition", "charges", "cost"],
    "fees": ["fee", "fee structure", "tuition", "charges"],
    "placement": ["placements", "campus recruitment", "hiring", "job offers", "package"],
    "placements": ["placement", "campus recruitment", "companies", "package"],
    "hostel": ["accommodation", "dormitory", "residence", "warden", "hostel facility"],
    "faculty": ["faculties", "faculty members", "professors", "teaching staff", "all faculty"],
    "faculties": ["faculty", "faculty members", "professors", "teaching staff", "all faculty"],
    "professor": ["professors", "faculty", "faculties", "teachers", "staff"],
    "professors": ["professor", "faculties", "faculty members", "professors"],
    "admission": ["admissions", "enrollment", "apply", "eligibility", "criteria"],
    "admissions": ["admission", "apply", "eligibility", "enrollment"],
    "exam": ["examination", "test", "assessment", "jee", "gate"],
    "library": ["books", "digital resources", "reading room", "e-library"],
    "scholarship": ["financial aid", "fellowship", "stipend", "merit"],
    "research": ["publication", "paper", "project", "innovation", "phd"],
    "sports": ["athletics", "games", "tournament", "gym", "fitness"],
    "lab": ["laboratories", "laboratory", "labs", "practical lab"],
    "labs": ["laboratories", "laboratory", "lab", "practical labs"],
    "laboratory": ["laboratories", "labs", "lab", "facilities"],
    "laboratories": ["labs", "laboratory", "lab", "practical laboratories"],
    "labourity": ["laboratories", "labs", "laboratory"],
    "labourities": ["laboratories", "labs", "laboratory"],
    "labouritiries": ["laboratories", "labs", "laboratory"],
    "laborataries": ["laboratories", "labs", "laboratory"],
    "club": ["clubs", "society", "sdc", "software development club", "student activity"],
    "clubs": ["club", "societies", "sdc", "software development club"],
    "sdc": ["software development club", "sdc mits", "software development club projects", "sdc developers"],
    "software": ["software development club", "sdc", "coding club"],
    "project": ["projects", "sdc projects", "campus portals", "portal"],
    "projects": ["project", "sdc projects", "campus portals", "portals"],
    "developer": ["developers", "creator", "built by", "sdc team"],
    "developers": ["developer", "creators", "built by", "sdc team members"],
    "infrastructure": ["campus", "facilities", "building", "amenities"],
    "course": ["programme", "curriculum", "syllabus", "subjects"],
    "mtech": ["m.tech", "master of technology", "postgraduate engineering"],
    "btech": ["b.tech", "bachelor of technology", "undergraduate engineering"],
    "mba": ["master of business administration", "management", "pgdm"],
    "phd": ["doctorate", "research programme", "doctoral"],
    "cse": ["computer science engineering", "cs", "computer science"],
    "csd": ["computer science and design", "cs design", "c.s.d"],
    "ece": ["electronics communication engineering", "electronics", "ec"],
    "me": ["mechanical engineering", "mechanical"],
    "ce": ["civil engineering", "civil"],
    "it": ["information technology", "information technology engineering"],
    "ai": ["artificial intelligence", "iot ai", "internet of things"],
    "iot": ["internet of things", "iot ai", "connected devices"],
    "mac": ["mathematics and computing", "math computing"],
    "faculties": ["faculty members", "professors", "teaching staff", "all faculty"],
}


def generate_multi_queries_local(question: str) -> list[str]:
    """
    Generate query variations locally (zero API tokens).
    Integrates Pre-NLP spell correction, synonym expansion, and domain enrichment.
    """
    import re
    from app.services.nlp_preprocessor import preprocess_query
    nlp_info = preprocess_query(question)
    q = nlp_info["clean_query"].strip()
    variations: list[str] = [q]
    
    # Include the preprocessed retrieval enriched query
    enriched_retrieval = nlp_info.get("retrieval_query")
    if enriched_retrieval and enriched_retrieval != q:
        variations.append(enriched_retrieval)

    # ── Variation 2: Synonym expansion ────────────────────────────────────────
    words = re.split(r'(\s+)', q)   # preserve whitespace tokens
    syn_words = []
    for w in words:
        lower = w.lower().rstrip('?.,;:')
        if lower in _SYNONYM_MAP:
            # Replace the word with its first synonym
            syn_words.append(_SYNONYM_MAP[lower][0])
        else:
            syn_words.append(w)
    syn_variant = "".join(syn_words).strip()
    if syn_variant != q:
        variations.append(syn_variant)

    # ── Variation 3: MITS-enriched context rephrasing ────────────────────────
    # Extract main topic words (drop common stop words) to build a richer query
    stop = {"what", "is", "the", "of", "in", "at", "for", "a", "an", "and",
            "or", "to", "how", "do", "does", "i", "me", "my", "can", "will",
            "are", "was", "be", "get", "tell", "about", "give", "show"}
    topic_words = [w for w in re.split(r'\W+', q.lower()) if w and w not in stop]
    mits_prefix = "MITS Gwalior Madhav Institute of Technology and Science"
    if topic_words:
        enriched = f"{mits_prefix} {' '.join(topic_words[:6])}"
    else:
        enriched = mits_prefix
    if enriched not in variations:
        variations.append(enriched)

    # ── Ensure we always return at least [original] ───────────────────────────
    return variations[:4]   # original + up to 3 variations


async def generate_multi_queries(question: str) -> list[str]:
    """
    Public API: generate multi-query variations for RAG retrieval.

    Uses local keyword-expansion (no API call, zero OTPM tokens consumed).
    Previously used a Groq API call (now disabled to stay within the
    1,000 OTPM free-tier limit — that budget is needed for the main LLM answer).

    [GROQ — DISABLED to save OTPM budget]
    # from app.services.llm_service import _groq_client
    # completion = await _groq_client.chat.completions.create(
    #     model=settings.GROQ_MODEL,
    #     messages=[{"role": "user", "content": prompt}],
    #     temperature=0.4,
    #     max_tokens=200,
    # )
    """
    try:
        return generate_multi_queries_local(question)
    except Exception as e:
        logger.warning(f"Multi-query local generation failed: {e}")
        return [question]
