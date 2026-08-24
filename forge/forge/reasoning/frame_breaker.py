"""FrameBreaker: is there a fundamentally simpler problem hiding under this one?"""
from __future__ import annotations

from ..schemas import FrameBreak, IntentAnalysis, PremiseAudit


def evaluate_frame(intent: IntentAnalysis, premises: PremiseAudit) -> FrameBreak:
    reasoning: list[str] = []
    triggered = False
    superior_frame = None

    if intent.xy_problem_detected:
        triggered = True
        superior_frame = "automation"
        reasoning.append("XY-problem detected: user's literal request targets a proxy method, not the goal itself.")
        reasoning.append(intent.xy_explanation or "A more direct route to the actual objective exists.")

    for finding in premises.defective_findings:
        triggered = True
        reasoning.append(f"Premise '{finding.premise}' is FALSE ({finding.defect_type}): {finding.reason}")
        if superior_frame is None:
            superior_frame = "corrected-premise approach"

    if not triggered:
        reasoning.append("No superior frame identified; the requested frame appears sound.")

    return FrameBreak(triggered=triggered, reasoning=reasoning, superior_frame=superior_frame)
