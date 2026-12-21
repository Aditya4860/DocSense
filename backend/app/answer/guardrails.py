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
    """Skip the LLM when nothing was retrieved, or the best reranker score is under `min_score`.

    Otherwise the prompt's not-covered rule decides, which is all it does by default
    (`min_score` 0): the reranker scores everyday wording of in-scope questions as low as
    off-topic ones, so no threshold separates them.
    """
    if not scores:
        return True
    return score_check_on(mode, min_score) and max(scores) < min_score


def score_check_on(mode: RetrievalMode, min_score: float) -> bool:
    """Whether retrieval alone can decline: only reranker scores are relevance probabilities."""
    return mode == "hybrid_rerank" and min_score > 0
