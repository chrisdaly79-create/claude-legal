"""IntentAnalyzer: what is the user actually trying to accomplish?

Runs a heuristic fast-path first (deterministic, offline-safe, and what the
test suite exercises), then — if a live (non-mock) provider is available —
asks the model to refine/extend the result. The heuristic path is not a
toy: it is the thing that makes XY-problem detection and constraint/
assumption separation testable without a model server running.
"""
from __future__ import annotations

import re
from typing import Optional

from .. import prompts
from ..providers.base import ModelProvider
from ..schemas import IntentAnalysis

_BULK_NOUNS = r"(files?|images?|photos?|records?|rows?|filenames?|documents?|entries|items?)"
_MANUAL_LANGUAGE = r"(manually|by hand|one[- ]by[- ]one|one at a time|by myself|keyboard shortcuts?)"
_OUTSOURCE_LANGUAGE = r"(hire|freelancer|outsource|pay someone|cheapest way to hire|find (?:someone|people) to)"
_COUNT_RE = re.compile(r"\b(\d{1,3}(?:,\d{3})+|\d{2,})\b")

_CONSTRAINT_HINTS = re.compile(
    r"(production (server|environment)|cannot have|not allowed to|must not|is not permitted|"
    r"company polic|compliance requires|air[- ]gapped|no internet access|regulatory|"
    r"can'?t install|without (installing|access to))",
    re.IGNORECASE,
)


def _detect_xy_problem(request: str) -> tuple[bool, str, Optional[str]]:
    """Detect 'asking how to do X (manually/by outsourcing) at a scale where
    an automated route is obviously superior' — the canonical XY-problem shape
    for this domain (bulk repetitive operations)."""
    lower = request.lower()
    noun_match = re.search(_BULK_NOUNS, lower)
    has_manual_or_outsource = re.search(_MANUAL_LANGUAGE, lower) or re.search(_OUTSOURCE_LANGUAGE, lower)
    count_match = _COUNT_RE.search(request)
    count = int(count_match.group(1).replace(",", "")) if count_match else 0

    if noun_match and has_manual_or_outsource and count >= 20:
        noun = noun_match.group(1)
        explanation = (
            f"The request asks how to perform a repetitive operation on ~{count} {noun} "
            "manually or via hired manual labor. At this scale, a short script is faster, cheaper, more accurate, "
            "and trivially re-runnable — manual/outsourced execution at volume is the inferior route, not the goal."
        )
        return True, explanation, "automation"
    return False, "", None


def _extract_constraints_and_assumptions(request: str) -> tuple[list[str], list[str]]:
    """Split declarative clauses in the request into legitimate constraints
    (environment/policy facts that must be preserved) vs. assumptions
    (claims about how something works, which are open to challenge)."""
    constraints: list[str] = []
    assumptions: list[str] = []
    # Split on sentence-ish boundaries.
    clauses = re.split(r"(?<=[.!?;])\s+|,\s+(?=\w)", request.strip())
    for clause in clauses:
        clause = clause.strip().rstrip(".!?")
        if not clause or len(clause) < 6:
            continue
        if _CONSTRAINT_HINTS.search(clause):
            constraints.append(clause)
        elif re.search(r"\b(can'?t|cannot|doesn'?t|does not|isn'?t|is not|won'?t|will not)\b", clause, re.IGNORECASE):
            assumptions.append(clause)
    return constraints, assumptions


def heuristic_intent(request: str) -> IntentAnalysis:
    xy_detected, xy_explanation, _superior = _detect_xy_problem(request)
    constraints, assumptions = _extract_constraints_and_assumptions(request)

    actual_objective = request.strip()
    correction = None
    proposed_method_defective = False
    if xy_detected:
        proposed_method_defective = True
        correction = xy_explanation

    success_conditions = ["The user's stated need is met"] if not xy_detected else [
        "The underlying task (not just the literal method asked about) is completed correctly and verifiably."
    ]

    return IntentAnalysis(
        surface_request=request.strip(),
        actual_objective=actual_objective,
        constraints=constraints,
        preferences=[],
        assumptions=assumptions,
        hidden_dependencies=[],
        success_conditions=success_conditions,
        xy_problem_detected=xy_detected,
        xy_explanation=xy_explanation,
        proposed_method_defective=proposed_method_defective,
        correction=correction,
    )


async def analyze_intent(
    request: str,
    *,
    provider: Optional[ModelProvider] = None,
    state: Optional[dict] = None,
) -> IntentAnalysis:
    result = heuristic_intent(request)

    if provider is None or provider.name == "mock":
        return result

    try:
        llm_result = await provider.generate_structured(
            system=prompts.load("intent"),
            messages=[{"role": "user", "content": request}],
            schema=IntentAnalysis,
        )
    except Exception:  # noqa: BLE001 — heuristic result is a valid fallback
        return result

    # Merge: prefer the heuristic's deterministic XY/constraint findings (they're
    # pattern-verified), but take the LLM's richer objective/assumption text when
    # the heuristic found nothing.
    merged = llm_result.model_copy()
    if result.xy_problem_detected:
        merged.xy_problem_detected = True
        merged.xy_explanation = merged.xy_explanation or result.xy_explanation
        merged.proposed_method_defective = True
        merged.correction = merged.correction or result.correction
    if result.constraints:
        merged.constraints = list({*merged.constraints, *result.constraints})
    return merged
