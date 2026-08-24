"""InformationGapAnalyzer: does answering this well require current external information?"""
from __future__ import annotations

import re

from ..schemas import FrameBreak, InformationGap, IntentAnalysis, PremiseAudit

_TRIGGER_KEYWORDS = [
    "latest", "current", "newest", "most recent", "up to date", "up-to-date",
    "price", "cost of", "available now", "in stock",
    "version of", "release of", "changelog",
    "law", "regulation", "statute", "compliance",
    "breaking", "just announced", "as of today", "this week", "this year",
]

_VERSION_RE = re.compile(r"\bv?\d+\.\d+(\.\d+)?\b")


def find_gaps(intent: IntentAnalysis, premises: PremiseAudit, frame: FrameBreak) -> InformationGap:
    text = f"{intent.surface_request} {intent.actual_objective}".lower()
    reasons: list[str] = []

    for kw in _TRIGGER_KEYWORDS:
        if kw in text:
            reasons.append(f"trigger phrase: {kw!r}")

    if _VERSION_RE.search(text):
        reasons.append("references a specific version number — worth confirming currency")

    uncertain = [f.premise for f in premises.findings if f.status.value in {"UNCERTAIN", "LIKELY"}]
    if uncertain:
        reasons.append(f"{len(uncertain)} premise(s) not verifiable from internal knowledge alone")

    requires_research = bool(reasons)
    queries: list[str] = []
    if requires_research:
        queries.append(intent.actual_objective)
        for kw in _TRIGGER_KEYWORDS:
            if kw in text:
                queries.append(f"{intent.actual_objective} {kw}")
                break

    return InformationGap(requires_research=requires_research, reasons=reasons, queries=queries[:3])
