"""Relevance-based memory retrieval — keyword-overlap scoring, no full-DB dump into prompts."""
from __future__ import annotations

import re

from .store import MemoryItem, MemoryStore

_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "to", "of", "in", "on", "for", "and", "or",
    "with", "this", "that", "it", "i", "you", "do", "does", "how", "what", "can", "please",
}


def _tokenize(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall(text.lower()) if w not in _STOPWORDS and len(w) > 2}


def relevant_memories(store: MemoryStore, query: str, *, top_k: int = 5, categories: list[str] | None = None) -> list[MemoryItem]:
    query_tokens = _tokenize(query)
    if not query_tokens:
        return []

    scored: list[tuple[float, MemoryItem]] = []
    pool = []
    for cat in (categories or [None]):
        pool.extend(store.all(cat) if cat else store.all())
    seen_ids = set()
    for item in pool:
        if item.id in seen_ids:
            continue
        seen_ids.add(item.id)
        item_tokens = _tokenize(item.text)
        if not item_tokens:
            continue
        overlap = len(query_tokens & item_tokens)
        if overlap == 0:
            continue
        score = overlap / max(len(query_tokens), 1)
        # Recency tiebreak: newer memories nudge ahead of equally-relevant old ones.
        score += min(item.created_at / 1e13, 0.01)
        scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _score, item in scored[:top_k]]
