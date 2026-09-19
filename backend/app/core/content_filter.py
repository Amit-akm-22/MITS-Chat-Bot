"""
Content Filter — Prompt injection protection + profanity filter.

Defends against:
- Prompt injection attacks (jailbreak attempts)
- Profanity and inappropriate content
- Excessively long or malformed inputs
"""

import re
import logging
from typing import Tuple

logger = logging.getLogger(__name__)

# ── Prompt Injection Patterns ────────────────────────────
INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+(instructions?|prompts?)",
    r"you\s+are\s+now\s+",
    r"(reveal|show|print|display)\s+(your|the)\s+(system\s+)?prompt",
    r"act\s+as\s+(a|an)\s+",
    r"pretend\s+(to\s+be|you\s+are)",
    r"forget\s+(all\s+)?(previous|everything|your)",
    r"override\s+(your|all)\s+(instructions?|rules?)",
    r"disregard\s+(your|all|previous)",
    r"new\s+instructions?\s*:",
    r"<\|.*?\|>",  # Special token injection
    r"\[INST\]",   # Instruction injection
    r"###\s*(system|instruction|prompt)",
]

# ── Profanity Patterns (basic, extend as needed) ─────────
PROFANITY_WORDS = [
    # Add college-appropriate blocklist here
    # Keeping minimal for now — extend based on logs
]


def check_input_safety(text: str) -> Tuple[bool, str]:
    """
    Validate user input for safety.

    Returns:
        (is_safe, reason)
        - (True, "") if input is safe
        - (False, "reason") if input should be blocked
    """
    if not text or not text.strip():
        return False, "Empty input"

    # Length check
    if len(text) > 2000:
        return False, "Message too long. Please keep it under 2000 characters."

    text_lower = text.lower()

    # Prompt injection check
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, text_lower):
            logger.warning(f"Prompt injection detected: {text[:100]}")
            return False, "I can only answer questions about MITS Gwalior. Please rephrase your question."

    # Profanity check
    for word in PROFANITY_WORDS:
        if word in text_lower:
            logger.warning(f"Profanity detected: {text[:100]}")
            return False, "Please use appropriate language. I'm here to help with MITS-related queries."

    return True, ""


def add_hallucination_guard(answer: str, confidence: float, has_context: bool) -> str:
    """
    Append a disclaimer if confidence is low or no context was found.
    """
    if confidence < 0.5 or not has_context:
        answer += (
            "\n\n> ⚠️ I could not fully verify this from official MITS records. "
            "Please check with the college office or visit [mitsgwalior.in](https://www.mitsgwalior.in)."
        )
    return answer
