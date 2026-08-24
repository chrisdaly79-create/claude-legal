"""PremiseAuditor: classify every material premise VERIFIED..UNNECESSARY, flagging defects."""
from __future__ import annotations

import re
from typing import Optional

from .. import prompts
from ..providers.base import ModelProvider
from ..schemas import IntentAnalysis, PremiseAudit, PremiseFinding, PremiseStatus

# A small curated set of common false technical premises. Not exhaustive by
# design — it's the deterministic fast-path for well-known cases; a live LLM
# provider covers the long tail (see audit_premises below).
_KNOWN_FALSE_PREMISES: list[tuple[re.Pattern, str, str]] = [
    (
        re.compile(r"python.{0,20}(can'?t|cannot|is unable to).{0,20}(read|open|parse).{0,10}csv", re.IGNORECASE),
        "category_error",
        "Python's standard library (`csv`) and pandas read CSV natively; no Excel automation is needed.",
    ),
    (
        re.compile(r"(you have to|need to|must).{0,20}excel.{0,20}(to|for).{0,20}csv", re.IGNORECASE),
        "unnecessary_dependency",
        "CSV is a plain-text format; Excel is one of many optional editors for it, not a requirement to read it.",
    ),
    (
        re.compile(r"javascript.{0,15}(can'?t|cannot).{0,15}(run|execute).{0,15}(outside|without).{0,15}browser", re.IGNORECASE),
        "obsolete_approach",
        "Node.js (and Deno/Bun) run JavaScript outside a browser; this hasn't required a browser since ~2009.",
    ),
    (
        re.compile(r"git.{0,15}(can'?t|cannot|doesn'?t support).{0,15}(rename|renam)", re.IGNORECASE),
        "mistaken_technical_assumption",
        "Git tracks content, and detects renames via similarity heuristics (`git mv` / `git log --follow`).",
    ),
    (
        re.compile(r"regular expressions?.{0,20}(can'?t|cannot).{0,20}(parse|handle).{0,20}html", re.IGNORECASE),
        "mistaken_technical_assumption",
        "Regex *can* match simple fixed HTML fragments; the real issue is that arbitrary/nested HTML isn't a regular "
        "language — use a parser (BeautifulSoup/lxml) for arbitrary HTML, not 'regex can't touch HTML' as a blanket rule.",
    ),
]

_CONSTRAINT_MARKERS = re.compile(
    r"(production (server|environment)|cannot have|not allowed to|must not|is not permitted|"
    r"company polic|compliance requires|air[- ]gapped|no internet access|regulatory|"
    r"can'?t install|without (installing|access to))",
    re.IGNORECASE,
)


def _audit_clause(clause: str) -> PremiseFinding:
    for pattern, defect_type, reason in _KNOWN_FALSE_PREMISES:
        if pattern.search(clause):
            return PremiseFinding(premise=clause, status=PremiseStatus.FALSE, reason=reason, defect_type=defect_type)
    if _CONSTRAINT_MARKERS.search(clause):
        return PremiseFinding(
            premise=clause, status=PremiseStatus.VERIFIED,
            reason="Reads as a legitimate environment/policy constraint stated by the user; preserved as-is.",
        )
    return PremiseFinding(premise=clause, status=PremiseStatus.UNCERTAIN, reason="No verification signal available offline.")


def heuristic_audit(intent: IntentAnalysis) -> PremiseAudit:
    findings: list[PremiseFinding] = []
    seen = set()
    for clause in [*intent.assumptions, *intent.hidden_dependencies]:
        if clause in seen:
            continue
        seen.add(clause)
        findings.append(_audit_clause(clause))
    for clause in intent.constraints:
        if clause in seen:
            continue
        seen.add(clause)
        findings.append(PremiseFinding(
            premise=clause, status=PremiseStatus.VERIFIED,
            reason="Stated by the user as an environment/policy fact.",
        ))
    return PremiseAudit(findings=findings)


async def audit_premises(intent: IntentAnalysis, *, provider: Optional[ModelProvider] = None) -> PremiseAudit:
    result = heuristic_audit(intent)
    uncertain = [f.premise for f in result.findings if f.status == PremiseStatus.UNCERTAIN]

    if provider is None or provider.name == "mock" or not uncertain:
        return result

    try:
        llm_result = await provider.generate_structured(
            system=prompts.load("critic"),
            messages=[{"role": "user", "content": "Premises to audit:\n" + "\n".join(f"- {p}" for p in uncertain)}],
            schema=PremiseAudit,
        )
    except Exception:  # noqa: BLE001
        return result

    by_premise = {f.premise: f for f in llm_result.findings}
    merged_findings = [by_premise.get(f.premise, f) for f in result.findings]
    return PremiseAudit(findings=merged_findings)
