"""Source ranking: favor primary/official/government sources and recency."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from ..schemas import SourceResult

_OFFICIAL_TLDS = (".gov", ".edu")
_PRIMARY_HINTS = (
    "docs.", "developer.", "api.", "official", "github.com", "gitlab.com",
    "readthedocs.io", "python.org", "npmjs.com", "pypi.org",
)
_SECONDARY_HINTS = ("medium.com", "reddit.com", "quora.com", "pinterest.")


def classify_source_type(url: str) -> str:
    host = urlparse(url).netloc.lower()
    if any(host.endswith(tld) for tld in _OFFICIAL_TLDS):
        return "government" if host.endswith(".gov") else "official_docs"
    if any(hint in host for hint in _PRIMARY_HINTS):
        return "primary_source"
    if any(hint in host for hint in _SECONDARY_HINTS):
        return "secondary"
    return "unknown"


_SCORE_BY_TYPE = {
    "government": 1.0,
    "official_docs": 0.9,
    "primary_source": 0.8,
    "first_party_repo": 0.85,
    "unknown": 0.5,
    "secondary": 0.3,
}

_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def score_source(result: SourceResult, *, recency_matters: bool = False) -> float:
    source_type = result.source_type if result.source_type != "unknown" else classify_source_type(result.url)
    base = _SCORE_BY_TYPE.get(source_type, 0.5)
    if recency_matters and result.published_date:
        base += 0.1
    return min(base, 1.0)


def rank_sources(results: list[SourceResult], *, recency_matters: bool = False) -> list[SourceResult]:
    scored = []
    for r in results:
        r = r.model_copy()
        r.source_type = r.source_type if r.source_type != "unknown" else classify_source_type(r.url)
        r.quality_score = score_source(r, recency_matters=recency_matters)
        scored.append(r)
    return sorted(scored, key=lambda r: r.quality_score, reverse=True)
