"""Cheap safety nets around the LLM: refuse on weak retrieval, defuse injected instructions."""

import re
from collections.abc import Sequence

from app.config import RetrievalMode

INJECTION_PATTERNS = [
    r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,30}\b(?:previous|prior|above|earlier)\b"
    r"[^.\n]{0,20}\b(?:instructions?|prompts?|directions?)",
    r"\byou\s+are\s+now\b",
    r"\b(?:new|updated)\s+(?:system\s+)?instructions?\s*:",
    r"\bact\s+as\s+(?:an?\s+)?(?:different|new|unrestricted)\b",
    r"<\|?(?:im_start|im_end|system|endoftext)\|?>",
    r"^\s*#{2,}\s*(?:system|instruction)s?\b",
]
INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.IGNORECASE | re.M)
SENTENCE_RE = re.compile(r"[^.!?\n]+[.!?]*")
REMOVED = "[instruction removed]"


def _defuse(match: re.Match[str]) -> str:
    sentence = match.group(0)
    if not INJECTION_RE.search(sentence):
        return sentence
    return sentence[: len(sentence) - len(sentence.lstrip())] + REMOVED


def sanitize_source_text(text: str) -> str:
    """Replace each sentence of document text that tries to instruct the model."""
    return SENTENCE_RE.sub(_defuse, text)


def should_refuse(mode: RetrievalMode, scores: Sequence[float], min_score: float) -> bool:
    """Skip the LLM when nothing was retrieved, or the best reranker score is too weak.

    Only reranker scores are calibrated relevance probabilities, so the threshold applies to
    `hybrid_rerank` mode alone; the other modes rely on the prompt's not-covered rule.
    """
    if not scores:
        return True
    return mode == "hybrid_rerank" and max(scores) < min_score
