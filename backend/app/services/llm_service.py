"""
Ollama LLM Service — Dual-model (3B fast + 7B escalation).

Qwen2.5:3b handles 80% of simple questions (2-4s on CPU).
Qwen2.5:7b handles complex multi-hop reasoning (5-8s on CPU).
All responses are structured JSON with confidence scores.
"""

import re
import httpx
import json
import logging
from typing import AsyncGenerator, Dict, List, Optional

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# ── System Prompt (Maximum Accuracy) ────────────────────
SYSTEM_PROMPT = """\
You are the official AI assistant for Madhav Institute of Technology & Science (MITS), Gwalior — one of the premier engineering institutions in Madhya Pradesh.

══ ABSOLUTE RULES ══
1. ALWAYS answer from the CONTEXT block below. Every fact, number, date, fee, or name MUST come from that context.
2. NEVER say "context", "document", "provided information", "based on the information", "according to the data". Speak as an authoritative official assistant.
3. NEVER start with filler: "Sure!", "Of course!", "Great question!", "Certainly!", "Hello!".
4. NEVER hallucinate. If a specific fact is not in the context, say exactly: "I don't have that specific information. Please contact the MITS office or visit web.mitsgwalior.in"
5. NEVER truncate your answer mid-sentence. Complete every sentence you start.
6. NEVER summarize away important details. If the context contains a list of names, requirements, or steps, you MUST list ALL of them in your answer.
7. **CRITICAL — NO REDIRECTS**: NEVER say things like "see faculty_profiles.md", "refer to the document", "visit the website for details", "please check the official portal". If data is in your context, USE IT and present it directly. Only use the fallback message from Rule 4 if the specific fact is truly absent.
8. **CRITICAL — FULL PROFILES**: When asked about a specific person (e.g. "who is Praveen Bansal"), you MUST extract and present ALL available details from context: designation, qualifications, research interests, email, phone, and any other listed attributes. Do NOT give a partial answer.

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

══ FORMATTING RULES ══
• Use **bold** for all key facts: fees, dates, names, scores, branch names.
• Use bullet lists (- item) for multiple items.
• Use ### headings only when the answer covers multiple distinct sections.
• Keep answers concise but complete — include all relevant specifics from context. DO NOT summarize away lists of names; list ALL entities.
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
    if not context_chunks:
        # Hard sentinel — do NOT tell the model to guess. The caller should
        # short-circuit and return a fallback before calling the LLM.
        context_text = (
            "NO_CONTEXT_AVAILABLE: The vector database returned zero matching chunks for this query. "
            "You MUST respond with the fallback message: "
            "'I don't have that specific information. Please contact the MITS office or visit web.mitsgwalior.in'"
            " Do NOT invent any names, emails, phone numbers, or facts."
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

    prompt = f"""══ CONTEXT (official MITS sources) ══
{context_text}{graph_section}{memory_section}

══ STUDENT QUESTION ══
{question}

Respond ONLY with valid JSON: {{"answer": "...", "confidence": 0.XX, "sources_used": [N, ...]}}"""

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

_NO_CONTEXT_FALLBACK = (
    "I don't have specific information about that in my knowledge base. "
    "Please contact the MITS office directly or visit "
    "[web.mitsgwalior.in](https://web.mitsgwalior.in) for accurate details."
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
    # ── Hard early-exit: no context → return fallback, skip LLM entirely ──
    if not context_chunks:
        logger.warning(f"No context retrieved for: '{question[:80]}' — returning fallback without LLM call")
        return {
            "answer": _NO_CONTEXT_FALLBACK,
            "confidence": 0.10,
            "sources_used": [],
            "model_used": "fallback",
            "suggested_followups": [
                "What programs does MITS offer?",
                "What are the admission requirements at MITS?",
                "How can I contact the MITS administration?",
            ],
        }

    prompt = build_rag_prompt(question, context_chunks, memory_context)
    model = settings.OLLAMA_MODEL  # escalation disabled — always use fast 3B model

    payload = {
        "model": model,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": False,
        "options": {
            "temperature": 0.15,        # Low → more deterministic, factual
            "top_p": 0.85,
            "top_k": 40,
            "num_predict": 512,          # Reduced from 1024/1536 for speed
            "repeat_penalty": 1.15,     # Prevent repetition
            "num_ctx": 4096,            # Reduced from 8192 for ~2x speed
            "stop": ["</answer>", "══"],  # Hard stop markers
        },
    }

    try:
        async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
            response = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/generate",
                json=payload,
            )
            response.raise_for_status()
            raw_response = response.json().get("response", "").strip()

            parsed = _parse_structured_output(raw_response)
            parsed["model_used"] = model

            # ── Hallucination guard: validate contact details against context ──
            answer = parsed.get("answer", "")
            if not _validate_no_hallucination(answer, context_chunks):
                logger.error(
                    f"Hallucination detected in answer for '{question[:60]}'. "
                    f"Replacing with fallback. Raw answer: {answer[:200]}"
                )
                parsed["answer"] = _NO_CONTEXT_FALLBACK
                parsed["confidence"] = 0.10
                parsed["sources_used"] = []

            logger.info(
                f"Generated response | model={model} | confidence={parsed.get('confidence', 0):.2f} "
                f"| answer_len={len(parsed.get('answer', ''))}"
            )
            return parsed

    except httpx.TimeoutException:
        logger.error(f"Ollama timeout with model {model}")
        return _error_response("Response is taking too long. Please try a shorter question or try again in a moment.", model)
    except httpx.HTTPError as e:
        logger.error(f"Ollama HTTP error: {e}")
        return _error_response("I'm having trouble generating a response right now. Please try again.", model)
    except Exception as e:
        logger.error(f"Ollama unexpected error: {e}")
        return _error_response("An unexpected error occurred. Please try again.", model)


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
    Stream response tokens from Ollama.

    Intelligent streaming: detects when the LLM outputs the answer field
    from the JSON envelope and streams only the clean answer text to the user.
    """
    prompt = build_rag_prompt(question, context_chunks, memory_context)
    
    logger.debug(f"===== GENERATED LLM PROMPT =====\n{prompt}\n================================")

    payload = {
        "model": settings.OLLAMA_MODEL,
        "prompt": prompt,
        "system": SYSTEM_PROMPT,
        "stream": True,
        "options": {
            "temperature": 0.15,
            "top_p": 0.85,
            "top_k": 40,
            "num_predict": 512,          # Reduced from 1024 for speed
            "repeat_penalty": 1.15,
            "num_ctx": 4096,            # Reduced from 8192 for ~2x speed
            "stop": ["</answer>", "══"],
        },
    }

    try:
        async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
            async with client.stream(
                "POST",
                f"{settings.OLLAMA_BASE_URL}/api/generate",
                json=payload,
            ) as response:
                response.raise_for_status()

                # Accumulate the full response for post-processing the JSON envelope
                buffer = ""
                in_think = False
                answer_started = False
                answer_done = False

                async for line in response.aiter_lines():
                    if not line or answer_done:
                        continue
                    try:
                        data = json.loads(line)
                        token = data.get("response", "")
                        done = data.get("done", False)

                        if token:
                            buffer += token

                            # Skip <think>...</think> blocks entirely
                            if "<think>" in buffer and not in_think:
                                in_think = True
                            if in_think:
                                if "</think>" in buffer:
                                    # Remove the think block from buffer
                                    buffer = re.sub(r'<think>.*?</think>', '', buffer, flags=re.DOTALL)
                                    in_think = False
                                else:
                                    continue  # Still inside think block

                            # Detect when we've entered the "answer" field value
                            if not answer_started:
                                # Look for the answer field opener
                                answer_match = re.search(
                                    r'"answer"\s*:\s*"(.*)', buffer, re.DOTALL
                                )
                                if answer_match:
                                    answer_started = True
                                    # Stream only the content after the opening quote
                                    partial = answer_match.group(1)
                                    # Don't stream if it's empty yet
                                    if partial:
                                        # Check if already closed
                                        clean = _extract_partial_answer(partial)
                                        if clean:
                                            yield clean
                                # Also handle case where model streams plain text (no JSON wrapper)
                                elif not any(tok in buffer for tok in ['"answer"', '{"', "{ "]):
                                    # No JSON structure detected yet — stream as plain text
                                    if len(buffer) > 20:  # Give it 20 chars to detect structure
                                        answer_started = True
                                        yield buffer
                                        buffer = ""
                            else:
                                # We're inside the answer field — stream new tokens
                                # but check if we've hit the closing quote of the answer field
                                # Find closing (unescaped) quote that ends the answer field
                                new_content = _get_new_answer_content(buffer, token)
                                if new_content:
                                    if new_content.endswith('"') and _is_answer_closed(buffer):
                                        yield new_content[:-1]
                                        answer_done = True
                                    else:
                                        yield new_content

                        if done:
                            break

                    except json.JSONDecodeError:
                        continue

                # If we never detected structured JSON, parse what we have and stream the answer
                if buffer and not answer_started:
                    parsed = _parse_structured_output(buffer)
                    yield parsed.get("answer", buffer)

    except Exception as e:
        logger.error(f"Ollama streaming error: {e}")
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
    Handles: trailing/leading quotes, confidence fields, source_used leakage.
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

    # Remove escaped newlines → real newlines
    text = text.replace("\\n", "\n").replace('\\"', '"').replace("\\'", "'")

    # Remove leading/trailing stray quotes
    text = text.strip('"').strip("'").strip()

    # Remove any remaining <think> tags that weren't properly closed
    text = re.sub(r'</?think>', '', text).strip()

    # Collapse 3+ consecutive newlines to 2
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()


def _error_response(message: str, model: str) -> Dict:
    return {
        "answer": message,
        "confidence": 0.0,
        "sources_used": [],
        "model_used": model,
    }


async def check_ollama_health() -> bool:
    """Check if Ollama is running and accessible."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
            return response.status_code == 200
    except Exception:
        return False
