"""ResearchController: turn an information gap into verified findings.

create queries -> fetch from multiple providers -> rank -> detect contradictions
-> favor primary/current sources -> feed Claims with provenance back into the loop.
"""
from __future__ import annotations

import asyncio
import re

from ..config import Settings
from ..schemas import Claim, ConfidenceLevel, Evidence, InformationGap, ResearchFinding, SourceResult
from .ranking import rank_sources
from .sources import configured_providers, search_all

_RECENCY_WORDS = ("latest", "current", "newest", "recent", "today", "this year")
_NUMBER_RE = re.compile(r"\b\d[\d,.]*\b")


def _detect_numeric_contradictions(sources: list[SourceResult]) -> list[str]:
    """Cheap contradiction signal: if top sources cite meaningfully different
    numbers in similar sentences, flag it for human/LLM reconciliation rather
    than silently picking one."""
    numbers_by_source: list[tuple[str, set[str]]] = []
    for s in sources[:5]:
        nums = set(_NUMBER_RE.findall(s.snippet))
        if nums:
            numbers_by_source.append((s.url, nums))
    contradictions = []
    for i in range(len(numbers_by_source)):
        for j in range(i + 1, len(numbers_by_source)):
            url_a, nums_a = numbers_by_source[i]
            url_b, nums_b = numbers_by_source[j]
            if nums_a and nums_b and not (nums_a & nums_b):
                contradictions.append(
                    f"{url_a} cites {sorted(nums_a)[:3]} while {url_b} cites {sorted(nums_b)[:3]} — reconcile before relying on either."
                )
    return contradictions[:3]


class ResearchController:
    def __init__(self, settings: Settings):
        self.settings = settings

    def has_provider(self) -> bool:
        return bool(configured_providers(self.settings))

    async def research(self, gap: InformationGap, *, max_results_per_query: int = 5) -> list[ResearchFinding]:
        if not gap.requires_research or not gap.queries:
            return []
        if not self.has_provider():
            return [ResearchFinding(
                query=q,
                sources=[],
                synthesized_claims=[Claim(
                    text="No research provider configured (SEARXNG_BASE_URL / BRAVE_SEARCH_API_KEY / "
                         "TAVILY_API_KEY / EXA_API_KEY) — proceeding on internal knowledge only.",
                    confidence=ConfidenceLevel.UNKNOWN, source_type="system",
                )],
            ) for q in gap.queries]

        queries = gap.queries[: self.settings.max_research_queries]
        results = await asyncio.gather(*[self._research_one(q, max_results_per_query) for q in queries])
        return list(results)

    async def _research_one(self, query: str, max_results: int) -> ResearchFinding:
        recency_matters = any(w in query.lower() for w in _RECENCY_WORDS)
        raw_sources = await search_all(self.settings, query, max_results=max_results)
        ranked = rank_sources(raw_sources, recency_matters=recency_matters)
        contradictions = _detect_numeric_contradictions(ranked)

        claims: list[Claim] = []
        for s in ranked[:3]:
            confidence = (
                ConfidenceLevel.HIGH_CONFIDENCE if s.source_type in {"government", "official_docs", "primary_source"}
                else ConfidenceLevel.INFERENCE
            )
            claims.append(Claim(
                text=s.snippet or s.title,
                confidence=confidence,
                source_type=s.source_type,
                evidence=[Evidence(
                    url=s.url, source_title=s.title, source_type=s.source_type,
                    publication_date=s.published_date, excerpt=s.snippet, confidence=confidence,
                )],
            ))

        return ResearchFinding(query=query, sources=ranked, synthesized_claims=claims, contradictions=contradictions)
