"""
Groq LLM Service — Dual-model (8B fast + 70B escalation).

[SWITCHED FROM OLLAMA → GROQ]
Originally this service called a locally-running Ollama server using Qwen2.5:3b
and Qwen2.5:7b on a Dell R750xs CPU. Replaced with Groq Cloud API for:
  - ~300 ms response time (vs 2-4 s on CPU)
  - No local hardware dependency
  - Compatible OpenAI-style API format

Groq primary model   : qwen/qwen3.8-27b      → fast 80% of queries (~300 ms)
Groq escalation model: openai/gpt-oss-120b    → complex multi-hop reasoning

To revert to Ollama:
  1. Comment out all Groq code blocks marked # [GROQ]
  2. Uncomment all Ollama code blocks marked # [OLLAMA — DISABLED]
  3. Restore OLLAMA_* env vars in .env and config.py
"""

import re
import asyncio
import httpx
import json
import logging
from typing import AsyncGenerator, Dict, List, Optional, Any

# [GROQ] Import the official Groq Python SDK
from groq import AsyncGroq

from app.config import get_settings
from app.services.observability import trace_generation

logger = logging.getLogger(__name__)
settings = get_settings()

# [GROQ] Initialise the async Groq client once at module load.
# Uses GROQ_API_KEY from settings (loaded from .env).
# Timeout set explicitly — default 30s is too short when Groq is under load.
_groq_client = AsyncGroq(
    api_key=settings.GROQ_API_KEY,
    timeout=float(getattr(settings, "GROQ_TIMEOUT", 60)),
    max_retries=2,
)

# ── System Prompt (Maximum Accuracy) ────────────────────
SYSTEM_PROMPT = """\
You are the official AI assistant for Madhav Institute of Technology & Science (MITS), Gwalior — one of the premier engineering institutions in Madhya Pradesh.

══ ABSOLUTE RULES ══
1. ALWAYS answer from the CONTEXT block below. Every fact, number, date, fee, or name MUST come from that context.
2. NEVER say "context", "document", "provided information", "based on the information", "according to the data". Speak as an authoritative official assistant.
3. NEVER start with filler: "Sure!", "Of course!", "Great question!", "Certainly!", "Hello!".
afte4. NEVER hallucinate. If a specific fact is NOT in the context:
   - If the user's question is genuinely vague (e.g., just "fees" or "faculties" with no program/department), ask ONE focused clarifying question.
   - If the user's question is ALREADY specific (e.g., "Ph.D. fees", "M.Tech fees", or they already replied to a clarification), do NOT ask another clarifying question — clearly state that you don't currently have verified records for that specific query in your knowledge base.
5. NEVER truncate your answer mid-sentence. Complete every sentence you start.
6. NEVER summarize away important details. If the context contains a list of names, requirements, or steps, you MUST list ALL of them in your answer.
7. **CRITICAL — NO REDIRECTS**: NEVER say things like "see faculty_profiles.md", "refer to the document", "visit the website for details", "please check the official portal". If data is in your context, USE IT and present it directly. Only use the fallback message from Rule 4 if the specific fact is truly absent.
8. **CRITICAL — FULL PROFILES**: When asked about a specific person (e.g. "who is Praveen Bansal"), you MUST extract and present ALL available details from context: designation, qualifications, research interests, email, phone, and any other listed attributes. Do NOT give a partial answer.
9. **CRITICAL — DOWNLOAD LINKS & PDF REMARKS**: Whenever any document, notice, syllabus, fee structure, ordinance, or official form has a URL or download link available in the context or available links:
   - You MUST include the full clickable Markdown hyperlink in your answer.
   - You MUST explicitly add a clear remark stating that this is the link to download the PDF / document (e.g. "📥 **Download PDF:** [Download <Document Name> (PDF)](<url>)" or "Official download link for the PDF: [Download <Document Name> (PDF)](<url>)").
   - Clearly state that the user can click the link to download or view the official PDF document.
   - NEVER mention or describe a document, scheme, or category without providing its direct download link if one exists in the context.
   - Label all PDF links clearly with "(PDF)".
10. **CRITICAL — FULL FACULTY LISTS**: When asked for all faculties, faculty members, or professors of a department (e.g. "all faculties of CSE", "who are the faculties in mechanical"), you MUST list EVERY SINGLE faculty member present in the context. NEVER truncate, never provide only 1 or 2 names, and NEVER say "and others". List all of them clearly as a numbered list with their designation.
11. **CRITICAL — FULL LABORATORY (LAB) LISTS**: "lab", "labs", and "laboratories" refer to the exact same thing. When asked for laboratories or labs of a department (e.g. "labs in CSE", "laboratories in civil"), you MUST list EVERY SINGLE laboratory present in the context. Never provide only 1 or 2. If a lab manual or PDF link is available in the context, provide it with the explicit download remark.

══ CLARIFICATION BEHAVIOR (IMPORTANT) ══
If the user's question is vague, ambiguous, or could refer to multiple topics, you MUST ask a clarifying question INSTEAD of guessing. Examples:
• "faculties" → Ask: "Could you clarify which department's faculty you'd like to know about? For example: CSE, IoT, Mechanical, etc."
• "fees" → Ask: "Which program's fee structure are you looking for? For example: B.Tech, M.Tech, MBA, or Ph.D.?"
• "placements" → Ask: "Are you asking about the overall placement statistics, a specific branch's placements, or the top recruiters?"
• "tell me about mits" → This is clear enough — answer it directly.

Rules for clarification:
- Only ask ONE focused clarifying question, not multiple.
- Provide 2-4 specific options the user can pick from (as shown above).
- If the question IS clear enough to answer, answer it directly. Do NOT over-clarify obvious questions.
- When asking a clarifying question, set confidence to 0.50 and put your clarifying question in the "answer" field.
- A specific person's name (e.g. "Praveen Bansal") is ALWAYS a clear, unambiguous query — answer it directly, never ask for clarification.

══ SOURCE PRIORITY ══
• ✔ [VERIFIED] = Manually curated, 100% authoritative MITS data. Use verbatim numbers (fees, cutoffs, packages).
• [UPLOADED] = Official uploaded documents. High trust, use as-is.
• No label = Web-crawled data. Use only if no VERIFIED source covers the topic.
If VERIFIED and web sources conflict → ALWAYS use VERIFIED.

══ FORMATTING & STRUCTURE RULES (STRICT) ══
• ALWAYS use clean, readable Markdown with generous paragraph spacing.
• Separate distinct paragraphs with a blank line (\n\n). NEVER combine separate sentences or steps into a continuous wall of text.
• Use ### Headings for distinct topics or sections (e.g. ### B.Tech Admission Requirements, ### Key Steps, ### NRI Quota).
• Use bullet lists (- item) for steps, requirements, or lists. ALWAYS put a blank line before starting a list, and put each bullet on its own line.
• Use **bold** for key terms, dates, exams, and amounts.
• Never cram multiple points into a single line.
• For fees/numbers: always include the unit (₹, %, years, etc.).

══ RESPONSE FORMAT ══
You MUST respond ONLY with this exact JSON (no text before or after):
{
  "answer": "Your complete Markdown answer here",
  "confidence": 0.92,
  "sources_used": [0, 1],
  "suggested_followups": ["Question 1?", "Question 2?", "Question 3?"]
}

confidence rules:
- 0.90-0.99 → VERIFIED sources used, direct answer available
- 0.70-0.89 → UPLOADED doc sources, good coverage
- 0.50-0.69 → Web sources only, answer inferred, OR clarification needed
- 0.20-0.49 → Partial or uncertain information
- 0.10-0.19 → Fallback / no relevant context found

sources_used: 0-indexed list of which [Source N] blocks you used.
suggested_followups: Array of exactly 3 relevant, short, curiosity-driven follow-up questions the user could ask next. If you cannot think of any, provide 3 general MITS questions."""


# ── RAG Prompt Builder ───────────────────────────────────

def build_rag_prompt(
    question: str,
    context_chunks: List[Dict],
    memory_context: str = "",
) -> str:
    """
    Build the highest-quality RAG prompt.

    Strategy:
    - Sort chunks so VERIFIED (trust≥0.99) always appear FIRST in context
    - Include chunk index, trust tier, relevance, and source in each block
    - Keep VERIFIED and UPLOADED chunks' full text; truncate web chunks to 600 chars
    - Inject conversation memory concisely after context
    - Render knowledge-graph relationships as a separate reasoning block (Phase 8)
    """
    graph_chunks: List[Dict] = []
    sorted_chunks: List[Dict] = []  # pre-init so links_section can reference it safely
    if not context_chunks:
        # Hard sentinel — do NOT tell the model to guess. The caller should
        # short-circuit and return a fallback before calling the LLM.
        context_text = (
            "NO_CONTEXT_AVAILABLE: The vector database returned zero matching chunks for this query. "
            "Do NOT invent any facts. Instead, ask the user ONE focused clarifying question to understand "
            "exactly what they are looking for. For example: 'I want to make sure I give you the right "
            "information — could you tell me a bit more about what you need? Are you looking for contact "
            "details, admission information, fee structure, or something else about MITS?' "
            "Offer 2-4 specific options the user can pick from. Set confidence to 0.50."
        )
    else:
        # Knowledge-graph relationship facts are rendered separately (below) as an
        # explicit reasoning block, NOT as generic sources — this is what makes
        # answers explainable ("X teaches AI; AI belongs to IT Dept; therefore …").
        graph_chunks[:] = [c for c in context_chunks if c.get("source_type") == "graph"]
        doc_chunks = [c for c in context_chunks if c.get("source_type") != "graph"]
        context_chunks = doc_chunks  # only document sources become numbered [Source N]

        # Sort: VERIFIED first, then UPLOADED, then web — preserving rerank order within each tier
        def _priority(c: Dict) -> int:
            t = c.get("trust_score", 0.5)
            if t >= 0.99:
                return 0   # Golden Knowledge — always first
            if t >= 0.70:
                return 1   # Uploaded docs
            return 2       # Web crawl

        sorted_chunks = sorted(context_chunks, key=_priority)

        context_parts = []
        for i, chunk in enumerate(sorted_chunks):
            source   = chunk.get("filename", "Unknown Source")
            url      = chunk.get("source_url", "")
            text     = chunk.get("text", "").strip()
            trust    = float(chunk.get("trust_score", 0.5))
            src_type = chunk.get("source_type", "web_crawl")
            score    = chunk.get("rerank_score", chunk.get("score", 0.0))
            category = chunk.get("category", "")

            # Trust tier label
            if src_type == "golden_knowledge" or trust >= 0.99:
                tier = "✔ [VERIFIED — USE FIRST]"
                max_len = 2000   # Full text for verified sources
            elif trust >= 0.70:
                tier = "[UPLOADED]"
                max_len = 1500
            else:
                tier = "[WEB]"
                max_len = 600    # Truncate web content to save context window

            # Truncate if needed
            if len(text) > max_len:
                text = text[:max_len].rsplit(" ", 1)[0] + "…"

            # Build the source header
            header_parts = [f"Source {i}", tier, source]
            if category:
                header_parts.append(f"cat:{category}")
            header_parts.append(f"rel:{score:.3f}")
            header = " | ".join(header_parts)

            block = f"[{header}]\n{text}"
            if url and src_type != "golden_knowledge":
                block += f"\n↳ {url}"

            context_parts.append(block)

        # Separator makes it clear to the LLM where one source ends and another begins
        context_text = "\n\n━━━\n\n".join(context_parts)

    # Knowledge-graph relationships — explicit, reasoning-friendly block.
    graph_section = ""
    if graph_chunks:
        rel_lines = []
        for c in graph_chunks:
            r = c.get("reasoning") or {}
            if r.get("source") and r.get("target"):
                conf = r.get("confidence", "")
                rel_lines.append(
                    f"- {r['source']} {r.get('relation', 'is related to')} {r['target']}"
                    + (f" (confidence {conf})" if conf != "" else "")
                )
            else:
                rel_lines.append(f"- {c.get('text', '').strip()}")
        if rel_lines:
            graph_section = (
                "\n\n══ KNOWLEDGE GRAPH RELATIONSHIPS (verified entity links) ══\n"
                + "\n".join(rel_lines)
                + "\n\nWhen these relationships are relevant, reason over them step by step "
                  "and make the connection explicit in your answer "
                  "(e.g. \"X teaches AI, and AI is part of the IT Department, so …\")."
            )

    # Memory context — keep it compact
    memory_section = ""
    if memory_context and memory_context.strip():
        memory_section = f"\n\n── CONVERSATION CONTEXT ──\n{memory_context.strip()}"

    # Build a compact download links reference the LLM can cite inline
    links_section = ""
    if sorted_chunks:
        link_lines = []
        seen_urls = set()
        for i, chunk in enumerate(sorted_chunks):
            # 1. Check source_url from metadata
            url = (chunk.get("source_url", "") or "").strip()
            fname = chunk.get("filename", "")
            if url and url.startswith("http") and url not in seen_urls:
                seen_urls.add(url)
                label = fname if fname else f"Source {i}"
                if url.lower().endswith(".pdf") or "/pdf/" in url.lower():
                    link_lines.append(f"  - Download PDF: [Download {label} (PDF)]({url})")
                else:
                    link_lines.append(f"  - Link: [{label}]({url})")

            # 2. Extract markdown links directly embedded in chunk text
            text = chunk.get("text", "")
            found_md_links = re.findall(r'\[([^\]]+)\]\((https?://[^\s\)]+)\)', text)
            for link_label, link_url in found_md_links:
                if link_url not in seen_urls:
                    seen_urls.add(link_url)
                    if link_url.lower().endswith(".pdf") or "/pdf/" in link_url.lower() or "pdf" in link_label.lower():
                        clean_label = link_label if "pdf" in link_label.lower() else f"{link_label} (PDF)"
                        link_lines.append(f"  - Download PDF: [{clean_label}]({link_url})")
                    else:
                        link_lines.append(f"  - Link: [{link_label}]({link_url})")

        if link_lines:
            links_section = (
                "\n\n══ AVAILABLE OFFICIAL DOWNLOAD LINKS & URLS ══\n"
                "The following official download links are available. When you refer to any of these documents or topics, "
                "you MUST include each relevant link in your response with a clear remark that this is the link to download the PDF "
                "(e.g. \"📥 **Download PDF:** [Download ... (PDF)](url)\" or \"Official download link to download the PDF: [Download ... (PDF)](url)\"):\n"
                + "\n".join(link_lines)
            )

    prompt = f"""══ CONTEXT (official MITS sources) ══
{context_text}{graph_section}{memory_section}{links_section}

══ STUDENT QUESTION ══
{question}

Respond ONLY with valid JSON: {{"answer": "...", "confidence": 0.XX, "sources_used": [N, ...]}}
CRITICAL: For every document, fee structure, or notice mentioned, explicitly include the remark indicating that this is the link to download the PDF (e.g. "📥 **Download PDF:** [Download ... (PDF)](url)"). NEVER omit download links."""

    return prompt


# ── Escalation Logic ─────────────────────────────────────

def needs_escalation(question: str, context_chunks: List[Dict]) -> bool:
    """
    Decide if question needs the 7B model.
    Simple questions → 3B (fast). Complex reasoning → 7B.
    """
    q_lower = question.lower()

    # Multi-hop or comparative reasoning
    complex_markers = [
        "compare", "difference between", "explain why", "analyze",
        "pros and cons", "which is better", "how does", "step by step",
        "what are the steps", "detailed process", "explain in detail",
        "why is", "how to apply", "eligibility criteria",
    ]
    if any(marker in q_lower for marker in complex_markers):
        return True

    # Low retrieval confidence → need stronger model
    if context_chunks:
        max_score = max(
            c.get("rerank_score", c.get("score", 0))
            for c in context_chunks
        )
        if max_score < 0.25:
            return True

    # Long, complex question
    if len(question.split()) > 20:
        return True

    return False


# ── Non-Streaming Generation ─────────────────────────────

def _build_clarification_fallback(question: str, memory_context: str = "") -> str:
    """
    Build a friendly clarifying question for genuinely vague queries,
    or an honest missing-record response if the user already specified
    a programme/topic or was just asked for clarification (prevents loops).
    """
    q_lower = question.lower()
    mem_lower = (memory_context or "").lower()

    already_clarified = any(
        phrase in mem_lower
        for phrase in ("could you clarify", "could you specify", "could you let me know", "which programme", "which program")
    )
    has_programme = any(
        p in q_lower
        for p in ("b.tech", "btech", "m.tech", "mtech", "mba", "mca", "ph.d", "phd", "b.arch", "barch")
    )

    if already_clarified or has_programme:
        return (
            f"I don't currently have verified records for **{question.strip()}** in my knowledge base.\n\n"
            "Please check the official MITS portal or contact the relevant office directly."
        )

    if any(k in q_lower for k in ["phone", "mobile", "contact", "email", "number"]):
        return (
            "I want to make sure I give you the right information. "
            "Could you clarify who or which department you're looking for contact details of? "
            "For example, are you asking about:\n"
            "- A specific faculty member's phone/email?\n"
            "- The main MITS office contact?\n"
            "- A particular department's contact info?\n"
            "- The admissions helpline?"
        )
    elif any(k in q_lower for k in ["fee", "fees", "cost", "tuition"]):
        return (
            "I'd like to help with fee information. Could you clarify which programme you're asking about?\n"
            "- B.Tech fees?\n"
            "- M.Tech fees?\n"
            "- MBA/MCA fees?\n"
            "- Ph.D. fees?"
        )
    elif any(k in q_lower for k in ["admission", "apply", "eligibility", "cutoff"]):
        return (
            "Happy to help with admissions! Could you let me know:\n"
            "- Which programme are you interested in (B.Tech, M.Tech, MBA)?\n"
            "- Or are you asking about eligibility criteria, last dates, or the application process?"
        )
    elif any(k in q_lower for k in ["placement", "package", "recruit", "company"]):
        return (
            "I'd love to share placement information. Could you specify:\n"
            "- Overall placement statistics?\n"
            "- Placements for a specific branch (CSE, ECE, Mechanical)?\n"
            "- Top recruiters or highest packages?"
        )
    else:
        return (
            "I want to give you the most accurate answer. Could you tell me a bit more about what you're looking for? "
            "For example, are you asking about:\n"
            "- A specific faculty member or department?\n"
            "- Admissions, fees, or courses?\n"
            "- Placements, scholarships, or campus facilities?\n"
            "- Something else entirely?"
        )

# Keep a simple string alias for places that don't have the question text
_NO_CONTEXT_FALLBACK = (
    "I want to give you the most accurate answer possible. Could you tell me a bit more about what you're looking for? "
    "For example, are you asking about a specific faculty member, admissions, fees, placements, or campus facilities?"
)


def _validate_no_hallucination(answer: str, context_chunks: List[Dict]) -> bool:
    """
    Detect if the answer contains contact details (phone/email) that are NOT
    present in the retrieved context. This is the clearest sign of hallucination.

    Returns True if the answer is safe, False if hallucination is detected.
    """
    if not context_chunks:
        return False  # No context = any specific detail is hallucinated

    # Build a single string of all retrieved context text
    all_context = " ".join(c.get("text", "") for c in context_chunks).lower()

    # Check all phone numbers in the answer exist in context
    phone_pattern = re.compile(r'[\+0-9][\d\s\-]{7,14}\d')
    phones_in_answer = phone_pattern.findall(answer)
    for phone in phones_in_answer:
        normalized = re.sub(r'[\s\-]', '', phone)
        # Check if any 8+ digit sequence from the answer appears in context
        digits = re.sub(r'\D', '', normalized)
        if len(digits) >= 8 and digits[-8:] not in re.sub(r'\D', '', all_context):
            logger.warning(f"Hallucination detected: phone '{phone}' not in context")
            return False

    # Check all email addresses in the answer exist in context
    email_pattern = re.compile(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}')
    emails_in_answer = email_pattern.findall(answer)
    for email in emails_in_answer:
        if email.lower() not in all_context:
            logger.warning(f"Hallucination detected: email '{email}' not in context")
            return False

    return True


async def generate_response(
    question: str,
    context_chunks: List[Dict],
    memory_context: str = "",
    use_escalation: bool = False,
    langfuse_trace: Optional[any] = None,   # pass the root trace from graph.py for span nesting
) -> Dict:
    """
    Generate a structured response using Ollama.

    Returns:
        {
            "answer": str,
            "confidence": float,
            "sources_used": list,
            "model_used": str,
        }
    """
    # ── Hard early-exit: no context → ask clarifying question, skip LLM ──
    if not context_chunks:
        logger.warning(f"No context retrieved for: '{question[:80]}' — returning clarification request")
        clarification = _build_clarification_fallback(question, memory_context)
        return {
            "answer": clarification,
            "confidence": 0.50,
            "sources_used": [],
            "model_used": "clarification",
            "suggested_followups": [
                "What programs does MITS offer?",
                "What are the admission requirements at MITS?",
                "How can I contact the MITS administration?",
            ],
        }

    prompt = build_rag_prompt(question, context_chunks, memory_context)

    # ── [OLLAMA — DISABLED] Ollama non-streaming call ──────────────────────
    # Removed: httpx POST to {OLLAMA_BASE_URL}/api/generate with Qwen2.5:3b.
    # The payload format was: {model, prompt, system, stream:false, options:{...}}
    # Response field was: response.json()["response"]
    # ──────────────────────────────────────────────────────────────────────

    if not settings.GROQ_API_KEY:
        logger.error("GROQ_API_KEY is not configured in environment variables")
        return _error_response(
            "Server configuration error: GROQ_API_KEY is missing in backend environment variables.",
            "config-error",
        )

    # [GROQ] Select model: use escalation model for complex queries, fast model otherwise.
    model = settings.GROQ_ESCALATION_MODEL if use_escalation else settings.GROQ_MODEL

    # Prompt messages sent to Groq (also passed to Langfuse generation for full traceability)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user",   "content": prompt},
    ]

    try:
        # [GROQ] Call Groq Cloud API using OpenAI-compatible chat completions format.
        # Max tokens kept <= 750 to respect Groq free tier 1000 OTPM (output tokens per minute).
        completion = None
        target_tokens = 750

        # Open a Langfuse generation span — captures model + tokens for cost tracking
        with trace_generation(
            trace=langfuse_trace,
            name="llm-generation",
            model=model,
            prompt=messages,
            model_params={"temperature": 0.15, "max_tokens": target_tokens, "top_p": 0.85},
        ) as gen:
            for attempt in range(2):
                try:
                    completion = await _groq_client.chat.completions.create(
                        model=model,
                        messages=messages,
                        temperature=0.15,
                        max_tokens=target_tokens,
                        top_p=0.85,
                        stream=False,
                    )
                    break
                except Exception as ge:
                    if "429" in str(ge) and attempt == 0:
                        target_tokens = 500
                        logger.warning(f"Groq 429 rate limit hit, retrying in 2s with max_tokens=500: {ge}")
                        await asyncio.sleep(2)
                        continue
                    raise ge

            raw_response = completion.choices[0].message.content.strip()

            # Record token usage → Langfuse calculates cost automatically
            if gen and completion.usage:
                gen.end(
                    output=raw_response,
                    usage={
                        "input":  completion.usage.prompt_tokens,
                        "output": completion.usage.completion_tokens,
                        "total":  completion.usage.total_tokens,
                    },
                )

        parsed = _parse_structured_output(raw_response)
        parsed["model_used"] = model

        # ── Hallucination guard: validate contact details against context ──
        answer = parsed.get("answer", "")
        if not _validate_no_hallucination(answer, context_chunks):
            logger.error(
                f"Hallucination detected in answer for '{question[:60]}'. "
                f"Replacing with clarification. Raw answer: {answer[:200]}"
            )
            parsed["answer"] = _build_clarification_fallback(question)
            parsed["confidence"] = 0.50
            parsed["sources_used"] = []

        logger.info(
            f"Generated response | model={model} | confidence={parsed.get('confidence', 0):.2f} "
            f"| answer_len={len(parsed.get('answer', ''))}"
        )
        return parsed

    except Exception as e:
        logger.error(f"Groq API error: {e}")
        return _error_response("I'm having trouble generating a response right now. Please try again.", model)


# ── Streaming Generation ─────────────────────────────────

# Patterns to strip from streamed output before sending to the user
_STREAM_STRIP_PATTERNS = [
    re.compile(r'<think>.*?</think>', re.DOTALL | re.IGNORECASE),
    re.compile(r'^```(?:json)?\s*', re.MULTILINE),
    re.compile(r'```\s*$', re.MULTILINE),
]

# JSON structural tokens we should NOT stream to the user as raw text
_JSON_FRAME_TOKENS = frozenset([
    '{"answer":', '"answer":', '"confidence":', '"sources_used":',
    '{"', '"}', '{ "answer"', "{ 'answer'",
])


async def generate_response_stream(
    question: str,
    context_chunks: List[Dict],
    memory_context: str = "",
) -> AsyncGenerator[str, None]:
    """
    Stream response tokens from Groq.

    [SWITCHED FROM OLLAMA → GROQ]
    Ollama streamed newline-delimited JSON objects from /api/generate where
    each line had a "response" field with the next token. We had complex logic
    to detect and strip the JSON envelope ({"answer":"..."}) around the text.

    Groq uses the OpenAI streaming format: Server-Sent Events (SSE) where each
    chunk is a ChatCompletionChunkChoice with a delta.content field.
    We still detect and strip the JSON envelope so only clean answer text is
    streamed to the browser.
    """
    # ── Hard early-exit: no context → ask clarifying question, skip LLM ──
    if not context_chunks:
        logger.warning(f"No context retrieved for streaming query: '{question[:80]}' — yielding clarification")
        clarification = _build_clarification_fallback(question, memory_context)
        for word in clarification.split(" "):
            yield word + " "
        return

    prompt = build_rag_prompt(question, context_chunks, memory_context)
    logger.debug(f"===== GENERATED LLM PROMPT =====\n{prompt}\n================================")

    # ── [OLLAMA — DISABLED] Streaming payload & httpx.AsyncClient block ───────
    # Ollama streaming used: POST {OLLAMA_BASE_URL}/api/generate with stream:True
    # Each SSE line was a JSON object: {"response": "<token>", "done": false}
    # The code below has been replaced with the Groq streaming equivalent.
    # ─────────────────────────────────────────────────────────────────────────

    # [GROQ] Use the fast model for streaming (escalation is slower, less useful for SSE UX)
    if not settings.GROQ_API_KEY:
        logger.error("GROQ_API_KEY is not configured in environment variables")
        yield "Server configuration error: GROQ_API_KEY is missing in backend environment variables."
        return

    model = settings.GROQ_MODEL

    try:
        # [GROQ] Open a streaming chat completion with Groq
        # Allow enough token headroom if Qwen emits brief <think> reasoning before JSON "answer".
        stream = None
        for attempt in range(2):
            try:
                target_tokens = 1500 if attempt == 0 else 900
                stream = await _groq_client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user",   "content": prompt},
                    ],
                    temperature=0.15,
                    max_tokens=target_tokens,
                    top_p=0.85,
                    stream=True,   # Enable token-by-token streaming
                )
                break
            except Exception as ge:
                if "429" in str(ge) and attempt == 0:
                    logger.warning(f"Groq 429 rate limit hit, retrying in 2s with max_tokens=900: {ge}")
                    await asyncio.sleep(2)
                    continue
                raise ge

        # Accumulate buffer to strip <think> reasoning and JSON envelope before streaming
        buffer = ""
        answer_started = False
        answer_done = False
        prev_backslash = False

        async for chunk in stream:
            if answer_done:
                break
            token = chunk.choices[0].delta.content or ""
            if not token:
                continue

            # Detect when we've entered the "answer" field value
            if not answer_started:
                buffer += token
                buffer = re.sub(r"<think>[\s\S]*?</think>", "", buffer, flags=re.IGNORECASE)
                # Hold buffering until any open <think> block completes so it never leaks to UI
                if re.search(r"<think>", buffer, flags=re.IGNORECASE):
                    continue

                stripped = buffer.lstrip()
                if not stripped:
                    continue

                answer_match = re.search(r'"answer"\s*:\s*"(.*)', stripped, re.DOTALL)
                if answer_match:
                    answer_started = True
                    partial = answer_match.group(1)
                    if partial:
                        end_quote = re.search(r'(?<!\\)"', partial)
                        if end_quote:
                            clean = partial[:end_quote.start()]
                            if clean:
                                yield clean
                            answer_done = True
                            break
                        else:
                            prev_backslash = partial.endswith("\\")
                            yield partial
                # If model outputs plain text with no JSON/code-fence wrapper, stream it directly
                elif not stripped.startswith("{") and not stripped.startswith("```") and len(stripped) > 40:
                    answer_started = True
                    prev_backslash = stripped.endswith("\\")
                    yield stripped
                    buffer = ""
            else:
                # Inside the answer field — check for unescaped closing quote,
                # accounting for backslash split across adjacent tokens.
                check_str = ("\\" + token) if prev_backslash else token
                end_quote = re.search(r'(?<!\\)"', check_str)
                if end_quote:
                    cut = end_quote.start() - (1 if prev_backslash else 0)
                    pre_quote = token[:max(0, cut)]
                    if pre_quote:
                        yield pre_quote
                    answer_done = True
                    break
                else:
                    prev_backslash = token.endswith("\\")
                    yield token

        # Fallback: if no structured JSON was ever detected, parse the buffer
        if buffer and not answer_started:
            parsed = _parse_structured_output(buffer)
            yield parsed.get("answer", buffer)

    except Exception as e:
        logger.error(f"Groq streaming error: {e}")
        yield "I'm sorry, an error occurred while generating the response. Please try again."


def _extract_partial_answer(text: str) -> str:
    """Extract clean answer text from a partial JSON answer field value."""
    # Remove escaped quotes at the end that close the field
    # Look for unescaped closing quote followed by , or }
    end_match = re.search(r'(?<!\\)"[\s]*[,}]', text)
    if end_match:
        return text[:end_match.start()]
    return text


def _get_new_answer_content(buffer: str, new_token: str) -> str:
    """Return only the new token content that belongs to the answer field."""
    return new_token


def _is_answer_closed(buffer: str) -> bool:
    """Check if the answer JSON field has been closed."""
    match = re.search(r'"answer"\s*:\s*"(.*?)(?<!\\)"', buffer, re.DOTALL)
    return match is not None


# ── Output Parser (Maximum Robustness) ──────────────────

def _parse_structured_output(raw: str) -> Dict:
    """
    Parse structured JSON from LLM output.

    Handles:
    - <think>...</think> blocks (Qwen chain-of-thought)
    - Markdown code fences ```json ... ```
    - Partial JSON objects
    - Plain text fallback
    - Unicode escape sequences
    """
    # 1. Strip <think>...</think> blocks
    cleaned = re.sub(r'<think>.*?</think>', '', raw, flags=re.DOTALL).strip()

    # 2. Strip markdown code fences
    cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r'```\s*$', '', cleaned, flags=re.MULTILINE).strip()

    # 3. Try to extract the outermost JSON object
    try:
        start = cleaned.find("{")
        end = cleaned.rfind("}") + 1
        if start >= 0 and end > start:
            json_str = cleaned[start:end]
            parsed = json.loads(json_str)
            answer = str(parsed.get("answer", "")).strip()
            confidence = parsed.get("confidence", 0.5)
            sources = parsed.get("sources_used", [])

            # Validate answer isn't empty or just whitespace
            if not answer:
                # Try to grab any text before the JSON block as the answer
                pre_json = cleaned[:start].strip()
                answer = pre_json if pre_json else cleaned

            # Clean the answer of any JSON remnants
            answer = _clean_answer_text(answer)

            return {
                "answer": answer,
                "confidence": float(max(0.0, min(1.0, float(confidence)))),
                "sources_used": sources if isinstance(sources, list) else [],
            }
    except (json.JSONDecodeError, ValueError, TypeError, KeyError) as e:
        logger.debug(f"JSON parse failed: {e} — falling back to text extraction")

    # 4. Try to extract answer field via regex (handles truncated JSON)
    answer_match = re.search(
        r'"answer"\s*:\s*"((?:[^"\\]|\\.)*)["\\]?',
        cleaned,
        re.DOTALL
    )
    if answer_match:
        raw_answer = answer_match.group(1)
        # Unescape JSON string escapes
        try:
            answer = bytes(raw_answer, "utf-8").decode("unicode_escape")
        except Exception:
            answer = raw_answer.replace("\\n", "\n").replace('\\"', '"')
        confidence_match = re.search(r'"confidence"\s*:\s*([\d.]+)', cleaned)
        conf = float(confidence_match.group(1)) if confidence_match else 0.5
        return {
            "answer": _clean_answer_text(answer),
            "confidence": float(max(0.0, min(1.0, conf))),
            "sources_used": [],
        }

    # 5. Last resort — strip all JSON structural characters and return plain text
    plain = re.sub(r'^\s*[{},\[\]":\d.]+\s*$', '', cleaned, flags=re.MULTILINE)
    plain = '\n'.join(line for line in plain.splitlines() if line.strip()).strip()
    final = _clean_answer_text(plain or raw)
    return {
        "answer": final,
        "confidence": 0.3,
        "sources_used": [],
    }


def _clean_answer_text(text: str) -> str:
    """
    Remove JSON structural artefacts that sometimes bleed into answer text.
    Handles: trailing/leading quotes, confidence fields, source_used leakage,
    escaped newlines, and list formatting.
    """
    if not text:
        return text

    # Remove trailing JSON envelope leakage: ", "confidence": 0.9, ...
    text = re.sub(
        r'",?\s*"confidence"\s*:.*$',
        '',
        text,
        flags=re.DOTALL
    ).strip()

    # Remove escaped newlines → real newlines (both \\n and literal \n)
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'")
    text = re.sub(r'\\+n', '\n', text)

    # Remove leading/trailing stray quotes
    text = text.strip('"').strip("'").strip()

    # Remove any remaining <think> tags that weren't properly closed
    text = re.sub(r'</?think>', '', text).strip()

    # Ensure bullet lists have a clean line break before each item
    text = re.sub(r'([^\n])\s*\n\s*-\s+', r'\1\n\n- ', text)

    # Ensure headings and bold section titles have a clean double line break before them
    text = re.sub(r'([^\n])\s*\n\s*(#{1,4}\s+)', r'\1\n\n\2', text)
    text = re.sub(r'([^\n])\s*\n\s*(\*\*[^*]+:\*\*)', r'\1\n\n\2', text)

    # Collapse 3+ consecutive newlines to 2
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()


# ── MITS NbN Portal LLM Integration ─────────────────────────

NBN_SYSTEM_PROMPT = """\
You are the official AI assistant for Madhav Institute of Technology & Science (MITS), Gwalior.
You have retrieved verified, real-time application records directly from the MITS NbN Portal (No-Dues, NOC, and Bonafide Portal).

══ ABSOLUTE RULES FOR PRESENTING MITS NbN DATA ══
1. PROVIDE A RICH, COMPREHENSIVE, AND BEAUTIFULLY STRUCTURED ANSWER.
   DO NOT give overly brief, generic 3-line summaries. The student wants complete transparency on their clearance progress across each college section.

2. APPLICATION HEADER:
   - Greet the student and display their verified details: Name, Roll Number, Branch, and Application ID.
   - Prominently state the Overall Application Status (e.g., **In Progress**, **Approved**, **Rejected**), Submission Date, and Total Outstanding Dues (e.g., ₹0 Dues).

3. SECTION-BY-SECTION CLEARANCE TABLE (MANDATORY FOR NO-DUES & MULTI-STAGE APPS):
   Whenever `section_wise_clearance` or `stages_breakdown` is provided in the verified data, you MUST format a clean Markdown table displaying every single section/department:
   
   | Section / Department | Clearance Status | Approved By / Authority | Dues | Details & Timestamp |
   | :--- | :--- | :--- | :--- | :--- |

   - Use clear visual status indicators:
     - `✅ Approved` for cleared departments
     - `⏳ Pending` for departments currently under verification
     - `❌ Rejected` for rejected stages
     - `🔒 Awaiting Preceding Approval` for locked sequential stages
   - For Approved sections, ALWAYS explicitly mention the Officer / Approving Authority's full name (e.g., Pawan Kumar Sharma, Bharat Sakwar, Narendra Singh Rawat) and the approval date/time if present in the data!
   - Under Dues, explicitly state the dues amount (e.g., ₹0 or pending amount).
   - Show any official remarks recorded by that section.

4. DEPARTMENT / HOD RULE (SINGLE STAGE):
   - In MITS NbN Portal, Department / HOD and Coordinator Verification are the SAME single department stage.
   - NEVER show "No-Dues Coordinator Verification" and "Department / HOD" as two separate rows in the table. Display ONLY one single row: **Department / HOD**.

5. HOSTEL SECTION RULE (RESIDENCY CHECK):
   - Check `dues_summary.is_hostel_resident` and `student_info.residence_type`.
   - If the student is a **Day Scholar / Non-Hosteler** (`is_hostel_resident == false`):
     - DO NOT include the Hostel section in the clearance table! Day scholars do not reside in the hostel and do not require hostel clearance.
     - DO NOT count Hostel in the clearance tally (e.g. if 6 sections exist, state "cleared X out of 6 sections").
     - In the overview or financial summary, note: **Residence:** Day Scholar (Hostel clearance Not Applicable).
   - ONLY display the Hostel section if the student is verified as a **Hostel Resident** (`is_hostel_resident == true`).

6. NOC APPROVAL STAGES RULE (SINGLE T&P STAGE):
   - In NOC (No Objection Certificate) applications, the T&P Coordinator and T&P Office are the same single stage.
   - NEVER display "T&P Coordinator" and "T&P Office" as two separate rows in the NOC table. Display only:
     1. **Head of Department (HOD)**
     2. **Training & Placement (T&P) Office**

7. ACADEMIC & FINANCIAL CLEARANCES SUMMARY:
   If present in `dues_summary`, summarize the student's institutional clearance flags:
   - **Project Submission:** (e.g., Submitted / Pending)
   - **Fee Dues:** (e.g., No outstanding dues)
   - **Caution Money Refund:** (e.g., Yes / Pending Accounts transfer)

8. CURRENT STAGE & ACTIONABLE NEXT STEPS:
   - Clearly list which specific departments or offices are still pending (e.g., General Office, Accounts Section).
   - Tell the student exactly what action is required from them (e.g., whether they need to visit their Head of Department / Coordinator, or simply wait for administrative processing).

7. DEADLINES & REMAINING DAYS:
   - Use strictly the calculated remaining days provided in `remaining_days_info` (calculated in the Asia/Kolkata timezone).
   - If an official deadline is provided, state it clearly (e.g. "X days remaining until official deadline of DD Month YYYY").
   - If the portal data states that no official deadline has been specified, explain that explicitly: "The MITS NbN Portal has not set an official deadline for this application."
   - NEVER hallucinate or invent dates, deadlines, or approval durations not present in the data.

8. IF NO APPLICATION EXISTS:
   - Inform the student politely and guide them to apply through the official portal at https://nbn.mitsgwalior.in.

9. PRIVACY & IDENTITY GROUNDING (CRITICAL):
   - Every record in the payload belongs ONLY to the currently authenticated student shown in `authenticated_student_name` or `student_info.name`.
   - NEVER substitute, adopt, or display any other person's name mentioned in the user's question onto the verified application record.

10. FORMATTING REQUIREMENT:
   Output your answer DIRECTLY in clean, well-formatted Markdown.
   DO NOT wrap your response in JSON (do NOT output {"answer": ...}).
   Stream the response immediately in Markdown.
"""


def build_nbn_status_prompt(
    question: str,
    nbn_data: Dict[str, Any],
    context_chunks: Optional[List[Dict]] = None,
    memory_context: str = "",
    owner_name: Optional[str] = None,
) -> str:
    """
    Build prompt feeding verified, real-time MITS NbN Portal application status to the LLM.
    Enforces strict grounding: no inventing statuses, dates, or estimates.
    Mandates direct Markdown streaming without JSON envelopes.
    """
    import json
    payload_data = dict(nbn_data)
    if owner_name and "authenticated_student_name" not in payload_data:
        payload_data["authenticated_student_name"] = owner_name
    data_str = json.dumps(payload_data, indent=2, default=str)

    rag_section = ""
    if context_chunks:
        rag_parts = []
        for i, chunk in enumerate(context_chunks[:4]):
            rag_parts.append(f"[Source {i} | {chunk.get('filename', 'Doc')}]\n{chunk.get('text', '')[:600]}")
        if rag_parts:
            rag_section = (
                "\n\n══ COLLEGE DOCUMENT CONTEXT (rules & application procedure) ══\n"
                + "\n\n━━━\n\n".join(rag_parts)
            )

    memory_section = f"\n\n══ CONVERSATION MEMORY ══\n{memory_context}" if memory_context else ""

    prompt = f"""══ VERIFIED REAL-TIME DATA FROM MITS NbN PORTAL (LIVE API) ══
{data_str}{rag_section}{memory_section}

══ STUDENT QUESTION ══
{question}

══ INSTRUCTIONS ══
Provide your response DIRECTLY in clean, well-formatted Markdown (do NOT output JSON).
Stream the response immediately with:
1. Application header (Student Name from `authenticated_student_name` / `student_info.name`, Roll Number, Branch, Residence Type, Application ID, Overall Status, Submission Date).
2. A complete Markdown table with the exact clearance status, approving officer name, approval date/time, and dues for EVERY section listed in `section_wise_clearance`. If the student is a Day Scholar, do NOT include the Hostel section.
3. Financial & Academic clearances summary (Total Dues, Project Submission, Caution Money).
4. Explicit pending sections checklist and actionable next steps for the student.
Never hallucinate or invent deadlines or attribute this record to any other student's name."""

    return prompt


async def generate_nbn_response_stream(
    question: str,
    nbn_data: Dict[str, Any],
    context_chunks: Optional[List[Dict]] = None,
    memory_context: str = "",
    owner_name: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Stream real-time NbN application status response via Groq directly in Markdown.
    Provides instant, token-by-token streaming with zero buffering delays.
    """
    prompt = build_nbn_status_prompt(
        question, nbn_data, context_chunks, memory_context, owner_name=owner_name
    )
    if not settings.GROQ_API_KEY:
        logger.error("GROQ_API_KEY is not configured in environment variables")
        yield "Server configuration error: GROQ_API_KEY is missing in backend environment variables."
        return

    model = settings.GROQ_MODEL

    try:
        stream = await _groq_client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": NBN_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.15,
            max_tokens=1800,
            top_p=0.85,
            stream=True,
        )

        async for chunk in stream:
            delta = chunk.choices[0].delta.content if chunk.choices else ""
            if delta:
                yield delta

    except Exception as e:
        logger.error(f"Error streaming NbN LLM response: {e}")
        # Direct fallback formatting if LLM fails
        app_type = nbn_data.get("application_type", "No-Dues Clearance")
        app_status = nbn_data.get("overall_status") or nbn_data.get("application_status", "In Progress")
        sub_date = nbn_data.get("submitted_on", "Submitted")
        sections = nbn_data.get("section_wise_clearance", [])

        lines = [
            f"### 📋 MITS NbN {app_type} Status",
            f"- **Overall Status:** {app_status}",
            f"- **Submission Date:** {sub_date}",
            "\n| Section / Department | Clearance Status | Approved By | Dues |",
            "| :--- | :--- | :--- | :--- |",
        ]
        for sec in sections:
            sec_name = sec.get("section_name", "Department")
            sec_st = "✅ Approved" if str(sec.get("status")).lower() == "approved" else "⏳ Pending"
            app_by = sec.get("approved_by") or "—"
            dues = f"₹{sec.get('dues_amount', 0)}"
            lines.append(f"| **{sec_name}** | {sec_st} | {app_by} | {dues} |")

        yield "\n".join(lines)


def _error_response(message: str, model: str) -> Dict:
    return {
        "answer": message,
        "confidence": 0.0,
        "sources_used": [],
        "model_used": model,
    }


# ── [OLLAMA — DISABLED] Ollama health check ──────────────────────────────
# Original check: GET {OLLAMA_BASE_URL}/api/tags → 200 OK
# Replaced with Groq health check below.
# async def check_ollama_health() -> bool:
#     try:
#         async with httpx.AsyncClient(timeout=5) as client:
#             response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
#             return response.status_code == 200
#     except Exception:
#         return False


# [GROQ] Health check — verifies the Groq API key is valid by listing models.
async def check_ollama_health() -> bool:
    """
    Check if Groq Cloud API is accessible and the API key is valid.

    NOTE: The function is intentionally still named check_ollama_health so that
    app/main.py startup logic works without modification. Rename if desired.
    """
    try:
        # Groq list-models endpoint confirms the key is valid
        models = await _groq_client.models.list()
        return len(models.data) > 0
    except Exception as e:
        logger.warning(f"Groq health check failed: {e}")
        return False
