"""AdversarialValidator: try to prove the result wrong before it ships.

Runs as a logically independent pass — it does not trust the executor's own
success flag, it re-derives whether the actual objective was met.
"""
from __future__ import annotations

from typing import Optional

from .. import prompts
from ..providers.base import ModelProvider
from ..schemas import (
    ActionClass, ConfidenceLevel, ExecutionResult, IntentAnalysis, ResearchFinding,
    Strategy, ValidationIssue, ValidationResult,
)


def heuristic_validate(
    intent: IntentAnalysis,
    strategy: Strategy,
    result: ExecutionResult,
    evidence: Optional[list[ResearchFinding]] = None,
) -> ValidationResult:
    issues: list[ValidationIssue] = []

    if not result.success:
        issues.append(ValidationIssue(
            question="Did execution succeed?",
            finding=f"Execution reported failure: {result.error or 'unknown error'}",
            severity="blocking",
        ))

    ignored_errors = [tc for tc in result.tool_calls if tc.error and tc.action_class != ActionClass.DESTRUCTIVE]
    for tc in ignored_errors:
        issues.append(ValidationIssue(
            question="Did a tool return an error that was ignored?",
            finding=f"Tool '{tc.tool}' errored: {tc.error}",
            severity="major",
        ))

    if intent.xy_problem_detected and strategy.category.value == "direct":
        issues.append(ValidationIssue(
            question="Did we accidentally answer only the surface question?",
            finding=(
                "An XY-problem was detected (actual objective differs from the literal request), "
                "but the DIRECT (surface-request) strategy was executed instead of the corrected route."
            ),
            severity="blocking",
        ))

    if evidence:
        contradictions = [c for f in evidence for c in f.contradictions]
        if contradictions:
            issues.append(ValidationIssue(
                question="Are there contradictory facts?",
                finding=f"{len(contradictions)} contradiction(s) found across sources: {contradictions[:3]}",
                severity="major",
            ))

    blocking = [i for i in issues if i.severity == "blocking"]
    passed = not blocking
    answered_actual_goal = not any(
        "surface question" in i.question or "actual objective" in i.finding for i in issues
    )

    confidence = ConfidenceLevel.HIGH_CONFIDENCE if passed and not issues else (
        ConfidenceLevel.UNKNOWN if blocking else ConfidenceLevel.INFERENCE
    )

    corrective_action = None
    if blocking:
        corrective_action = (
            "Re-select a strategy that addresses the actual_objective (not just the surface_request), "
            "or re-run the failed tool calls after diagnosing root cause."
        )

    return ValidationResult(
        passed=passed, answered_actual_goal=answered_actual_goal, issues=issues,
        corrective_action=corrective_action, confidence=confidence,
    )


async def validate(
    intent: IntentAnalysis,
    strategy: Strategy,
    result: ExecutionResult,
    *,
    evidence: Optional[list[ResearchFinding]] = None,
    provider: Optional[ModelProvider] = None,
) -> ValidationResult:
    base = heuristic_validate(intent, strategy, result, evidence)

    if provider is None or provider.name == "mock" or not base.passed:
        return base

    try:
        llm_result = await provider.generate_structured(
            system=prompts.load("validator"),
            messages=[{
                "role": "user",
                "content": (
                    f"Actual objective: {intent.actual_objective}\n"
                    f"Strategy used: {strategy.name} — {strategy.description}\n"
                    f"Execution output: {result.output[:2000]}\n"
                    f"Execution succeeded: {result.success}"
                ),
            }],
            schema=ValidationResult,
        )
    except Exception:  # noqa: BLE001
        return base

    combined_issues = base.issues + llm_result.issues
    return ValidationResult(
        passed=base.passed and llm_result.passed,
        answered_actual_goal=base.answered_actual_goal and llm_result.answered_actual_goal,
        issues=combined_issues,
        corrective_action=base.corrective_action or llm_result.corrective_action,
        confidence=llm_result.confidence,
    )
