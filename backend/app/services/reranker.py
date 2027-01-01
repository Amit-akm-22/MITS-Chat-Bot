"""
Cross-Encoder Reranker — ms-marco-MiniLM-L-6-v2.

Two-stage scoring:
  1. Cross-encoder (semantic relevance): 0-1 normalized score
  2. Trust multiplier: boosts Golden Knowledge above equivalent web results

Golden Knowledge chunks win ANY tie-break — by design.
"""

import logging
import math
import re
from typing import Any, Dict, List, Optional

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_reranker: Optional[Any] = None
_reranker_unavailable: bool = False


def get_reranker() -> Optional[Any]:
    """Lazy-load and cache the cross-encoder singleton only when memory budget permits."""
    global _reranker, _reranker_unavailable
    if not settings.cross_encoder_active or _reranker_unavailable:
        return None
    if _reranker is None:
        try:
            from sentence_transformers import CrossEncoder

            logger.info("Loading reranker model: cross-encoder/ms-marco-MiniLM-L-6-v2")
            _reranker = CrossEncoder(
                "cross-encoder/ms-marco-MiniLM-L-6-v2",
                max_length=512,
            )
            logger.info("Reranker model loaded")
        except Exception as e:
            _reranker_unavailable = True
            logger.warning(f"CrossEncoder unavailable (using lightweight lexical/RRF fallback): {e}")
            return None
    return _reranker


def _sigmoid(x: float) -> float:
    """Normalize raw cross-encoder logit to 0-1 range."""
    return 1.0 / (1.0 + math.exp(-x))


def _trust_multiplier(trust: float) -> float:
    """
    Post-rerank trust score multiplier.

    Golden Knowledge (trust=1.0) gets a 1.5x bonus so it consistently
    outranks low-trust web-crawled content on equivalent relevance.
    This is the KEY mechanism that makes VERIFIED data appear first.
    """
    if trust >= 0.99:
        return 1.50   # Golden Knowledge — manually verified, maximum authority
    elif trust >= 0.70:
        return 1.15   # Uploaded documents — medium trust
    return 1.00       # Web-crawled pages — default, no boost


def _person_search_bonus(candidate: Dict) -> float:
    """Extra multiplier for chunks surfaced by the person/entity ILIKE search."""
    if candidate.get("search_type") == "person":
        return 1.40
    return 1.00


def _profile_content_bonus(candidate: Dict) -> float:
    """
    Boost chunks that contain explicit designations, official titles, or contact info
    over raw forum posts, discussion links, or casual mentions.
    """
    text = (candidate.get("text") or "").lower()
    fn = (candidate.get("filename") or "").lower()
    role_markers = (
        "designation", "contact", "email id", "assistant professor",
        "associate professor", "professor", "head of department",
        "incharge", "controller", "mobile :", "phone."
    )
    if any(m in text for m in role_markers) or any(m in fn for m in ("faculty", "contact", "profile")):
        return 1.35
    return 1.00


def rerank(
    question: str,
    candidates: List[Dict],
    top_k: int = 5,
    score_key: str = "text",
    min_score: float = -10.0,  # Lowered: web-crawled nav chunks can score very low
) -> List[Dict]:
    """
    Rerank retrieved chunks using cross-encoder + trust-score multiplier.

    Two-stage scoring:
    1. Cross-encoder (ms-marco-MiniLM-L-6-v2) computes semantic relevance
    2. Trust multiplier boosts Golden Knowledge chunks (verified data)
    """
    if not candidates:
        return []

    model = get_reranker()

    if model is not None:
        try:
            # Build query-document pairs — expand context window up to 1500 chars so person names aren't cut off
            pairs = [(question, c.get(score_key, "")[:1500]) for c in candidates]
            raw_scores = model.predict(pairs)
        except Exception as e:
            logger.warning(f"CrossEncoder inference failed, using lexical fallback: {e}")
            raw_scores = None
    else:
        raw_scores = None

    if raw_scores is None:
        # Pure-Python low-memory lexical + RRF + trust reranker (Render 512MB safe)
        q_tokens = set(re.findall(r"[a-z0-9]{2,}", (question or "").lower()))
        q_lower = (question or "").lower().strip()
        raw_scores = []
        for c in candidates:
            doc_text = (c.get(score_key, "") or "")[:1800].lower()
            doc_tokens = set(re.findall(r"[a-z0-9]{2,}", doc_text))
            overlap = (len(q_tokens & doc_tokens) / max(1, len(q_tokens))) if q_tokens else 0.0
            exact_bonus = 1.5 if q_lower and q_lower in doc_text else 0.0
            base_rrf = min(3.0, float(c.get("rrf_score") or c.get("score") or 0.0) * 6.0)
            pseudo_logit = -2.0 + overlap * 4.5 + exact_bonus + base_rrf
            raw_scores.append(pseudo_logit)

    # Attach scores with trust multiplier
    scored = []
    for i, raw_score in enumerate(raw_scores):
        raw_score = float(raw_score)

        person_bonus = _person_search_bonus(candidates[i])
        
        # Person-search chunks contain the exact searched name; protect them from min_score cutoff
        if candidates[i].get("search_type") == "person":
            adjusted_score = raw_score + 4.0
        else:
            adjusted_score = raw_score

        # Filter out clearly irrelevant chunks early
        if adjusted_score < min_score:
            logger.debug(f"Filtered chunk (score={raw_score:.2f}, adjusted={adjusted_score:.2f}): {candidates[i].get('filename', '?')}")
            continue

        trust = float(candidates[i].get("trust_score", 0.5))
        # Normalize to [0,1] then apply trust boost, person bonus, and profile content bonus
        normalized = _sigmoid(raw_score)
        final_score = normalized * _trust_multiplier(trust) * person_bonus * _profile_content_bonus(candidates[i])

        candidates[i]["rerank_score"] = round(final_score, 4)
        candidates[i]["raw_rerank_score"] = round(raw_score, 4)
        candidates[i]["normalized_score"] = round(normalized, 4)
        scored.append(candidates[i])

    # Sort by final score (descending)
    ranked = sorted(scored, key=lambda x: x["rerank_score"], reverse=True)

    # ── Fallback: if the cross-encoder filtered EVERYTHING (all below min_score),
    # return top-3 by RRF/raw embedding score so the LLM still has context.
    # This happens for queries like "who is X" where the person name appears only
    # briefly in a chunk — the cross-encoder under-scores it even though it's correct.
    if not ranked:
        logger.warning(
            f"Reranker filtered all {len(candidates)} candidates below min_score={min_score}. "
            f"Falling back to top-3 by embedding score."
        )
        fallback = sorted(candidates, key=lambda x: x.get("rrf_score", x.get("score", 0)), reverse=True)[:3]
        for c in fallback:
            c["rerank_score"] = round(_sigmoid(float(c.get("raw_rerank_score", -5.0))), 4)
            c.setdefault("raw_rerank_score", -5.0)
        return fallback

    # Always include at least 1 VERIFIED chunk if one exists in candidates,
    # even if its cross-encoder score is mediocre
    top_k_result = ranked[:top_k]
    verified_in_top = any(c.get("trust_score", 0) >= 0.99 for c in top_k_result)

    if not verified_in_top:
        # Find the best VERIFIED chunk from ranked (even if outside top_k)
        verified_chunks = [c for c in ranked if c.get("trust_score", 0) >= 0.99]
        if verified_chunks:
            # Replace the lowest-scoring non-verified chunk with the best verified one
            non_verified = [c for c in top_k_result if c.get("trust_score", 0) < 0.99]
            if non_verified:
                worst_non_verified = min(non_verified, key=lambda c: c["rerank_score"])
                top_k_result = [c for c in top_k_result if c != worst_non_verified]
                top_k_result.append(verified_chunks[0])
                # Re-sort after injection
                top_k_result = sorted(top_k_result, key=lambda x: x["rerank_score"], reverse=True)

    logger.info(
        f"Reranker: {len(candidates)} candidates → {len(top_k_result)} results | "
        f"top_score={top_k_result[0]['rerank_score'] if top_k_result else 'n/a'} | "
        f"verified_count={sum(1 for c in top_k_result if c.get('trust_score', 0) >= 0.99)}"
    )

    return top_k_result
