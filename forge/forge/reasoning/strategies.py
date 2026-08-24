"""StrategyGenerator: produce >=3 materially different routes to the actual objective.

Task-shape detection + template strategies is the deterministic backbone (so
this is testable offline and the acceptance scenarios are reproducible); a
live LLM provider, when configured, is asked to add/refine strategies on top.
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel as _BaseModel

from ..providers.base import ModelProvider
from ..schemas import (
    CapabilityRegistry, IntentAnalysis, ResearchFinding, Strategy, StrategyCategory, StrategyScores,
)

_BULK_FILE_RE = re.compile(
    r"(renam\w*|organiz\w*|dedup\w*|duplicat\w*|sort\w*|mov\w*|convert\w*|resiz\w*|tag\w*).{0,40}"
    r"(files?|images?|photos?|filenames?|documents?)",
    re.IGNORECASE,
)
_CALC_RE = re.compile(
    r"(calculat|comput|statistic|correlation|regression|aggregat|sum of|average|mean|median|standard deviation)",
    re.IGNORECASE,
)
_LOOKUP_RE = re.compile(r"(latest|current|newest|price|version of|what is the)", re.IGNORECASE)


def _detect_shape(intent: IntentAnalysis) -> str:
    text = f"{intent.surface_request} {intent.actual_objective}"
    if _BULK_FILE_RE.search(text):
        return "bulk_file_operation"
    if _CALC_RE.search(text):
        return "calculation"
    if _LOOKUP_RE.search(text):
        return "information_lookup"
    return "generic"


def _mk(id_: str, category: StrategyCategory, name: str, description: str, steps: list[str],
        tools: list[str], scores: dict) -> Strategy:
    return Strategy(
        id=id_, category=category, name=name, description=description, steps=steps,
        required_tools=tools, scores=StrategyScores(**scores),
    )


def _bulk_file_strategies(intent: IntentAnalysis) -> list[Strategy]:
    return [
        _mk(
            "direct-manual", StrategyCategory.DIRECT,
            "Do it manually / hire manual labor (as literally requested)",
            "Perform or outsource the operation file-by-file, exactly as asked.",
            ["Inspect each file", "Apply the change by hand (or coordinate hired workers to do so)", "Spot-check results"],
            [],
            dict(correctness=0.4, success_probability=0.5, goal_value=0.6,
                 implementation_effort=0.3, user_effort=0.9, execution_time=0.95, cost=0.85,
                 reversibility=0.4, reliability=0.3, maintainability=0.1,
                 risk_of_failure=0.7, unnecessary_complexity=0.2),
        ),
        _mk(
            "automation-script", StrategyCategory.AUTOMATION,
            "Write and run a script to do it automatically",
            "Use the python/terminal tools to enumerate the files and apply the transformation "
            "programmatically (e.g. pathlib for renames, hashlib content-hashing for duplicate detection).",
            ["List target files", "Compute the deterministic rule (rename pattern / content hash / etc.)",
             "Apply changes via script", "Verify against a dry-run diff before committing"],
            ["python", "terminal", "file_read", "file_write", "directory"],
            dict(correctness=0.9, success_probability=0.9, goal_value=0.95,
                 implementation_effort=0.3, user_effort=0.1, execution_time=0.05, cost=0.05,
                 reversibility=0.85, reliability=0.9, maintainability=0.8,
                 risk_of_failure=0.15, unnecessary_complexity=0.1),
        ),
        _mk(
            "existing-tool", StrategyCategory.EXISTING_TOOL,
            "Use an existing off-the-shelf utility",
            "Reach for a maintained tool built for this exact class of problem "
            "(e.g. fdupes/rmlint for duplicate detection, ExifTool/PowerRename for bulk rename) "
            "instead of writing custom code.",
            ["Identify a maintained tool for this operation", "Install it if not present",
             "Run it with a dry-run/preview flag first", "Apply for real"],
            ["terminal", "system_info"],
            dict(correctness=0.85, success_probability=0.8, goal_value=0.9,
                 implementation_effort=0.15, user_effort=0.2, execution_time=0.1, cost=0.05,
                 reversibility=0.7, reliability=0.85, maintainability=0.6,
                 risk_of_failure=0.2, unnecessary_complexity=0.15),
        ),
    ]


def _calculation_strategies(intent: IntentAnalysis) -> list[Strategy]:
    return [
        _mk(
            "direct-mental", StrategyCategory.DIRECT,
            "Reason through the numbers directly",
            "Estimate/derive the result via reasoning in the response, without executing code.",
            ["Work the arithmetic/statistics through prose reasoning"],
            [],
            dict(correctness=0.35, success_probability=0.5, goal_value=0.6,
                 implementation_effort=0.05, user_effort=0.1, execution_time=0.05, cost=0.0,
                 reversibility=0.9, reliability=0.3, maintainability=0.9,
                 risk_of_failure=0.6, unnecessary_complexity=0.0),
        ),
        _mk(
            "python-execution", StrategyCategory.CLI,
            "Compute it exactly with the Python tool",
            "Load the data and compute the result with an exact, re-runnable script rather than "
            "mental arithmetic — eliminates transcription and estimation error.",
            ["Load/parse the dataset", "Compute the statistic with a standard library/pandas",
             "Print and sanity-check the result"],
            ["python", "file_read"],
            dict(correctness=0.97, success_probability=0.95, goal_value=0.95,
                 implementation_effort=0.15, user_effort=0.05, execution_time=0.1, cost=0.0,
                 reversibility=0.95, reliability=0.95, maintainability=0.85,
                 risk_of_failure=0.05, unnecessary_complexity=0.05),
        ),
        _mk(
            "existing-tool-stats", StrategyCategory.EXISTING_TOOL,
            "Use a dedicated statistics/spreadsheet tool",
            "Use an existing analysis tool (spreadsheet formulas, a stats package) suited to the data size.",
            ["Open the dataset in the appropriate tool", "Apply the built-in statistical function",
             "Cross-check against a second method"],
            ["python"],
            dict(correctness=0.85, success_probability=0.85, goal_value=0.85,
                 implementation_effort=0.2, user_effort=0.3, execution_time=0.2, cost=0.05,
                 reversibility=0.9, reliability=0.85, maintainability=0.7,
                 risk_of_failure=0.15, unnecessary_complexity=0.1),
        ),
    ]


def _lookup_strategies(intent: IntentAnalysis) -> list[Strategy]:
    return [
        _mk(
            "direct-memory", StrategyCategory.DIRECT,
            "Answer from existing knowledge",
            "Answer immediately from training data without checking current sources.",
            ["State the answer from internal knowledge"],
            [],
            dict(correctness=0.4, success_probability=0.5, goal_value=0.5,
                 implementation_effort=0.0, user_effort=0.0, execution_time=0.0, cost=0.0,
                 reversibility=1.0, reliability=0.4, maintainability=1.0,
                 risk_of_failure=0.6, unnecessary_complexity=0.0),
        ),
        _mk(
            "research-verified", StrategyCategory.API,
            "Verify against current sources before answering",
            "Query configured research providers, favor primary/official sources, and reconcile "
            "any contradictions before answering.",
            ["Formulate targeted search queries", "Fetch and rank sources", "Reconcile contradictions",
             "Answer with cited, dated evidence"],
            ["search", "web_fetch"],
            dict(correctness=0.95, success_probability=0.85, goal_value=0.95,
                 implementation_effort=0.2, user_effort=0.05, execution_time=0.3, cost=0.05,
                 reversibility=1.0, reliability=0.85, maintainability=0.9,
                 risk_of_failure=0.15, unnecessary_complexity=0.1),
        ),
        _mk(
            "delegated-research", StrategyCategory.DELEGATED,
            "Delegate to a specialized research pass",
            "Run a dedicated multi-query research pass across several providers and cross-check "
            "before synthesizing — for higher-stakes or ambiguous current-facts questions.",
            ["Run parallel searches across providers", "Rank + dedupe sources", "Synthesize with provenance"],
            ["search", "web_fetch"],
            dict(correctness=0.93, success_probability=0.8, goal_value=0.9,
                 implementation_effort=0.35, user_effort=0.05, execution_time=0.45, cost=0.1,
                 reversibility=1.0, reliability=0.8, maintainability=0.85,
                 risk_of_failure=0.2, unnecessary_complexity=0.25),
        ),
    ]


def _generic_strategies(intent: IntentAnalysis) -> list[Strategy]:
    return [
        _mk(
            "direct", StrategyCategory.DIRECT,
            "Do exactly what was literally asked",
            "Answer/act on the surface request as stated, with no reframing.",
            ["Address the literal request"],
            [],
            dict(correctness=0.6, success_probability=0.7, goal_value=0.6,
                 implementation_effort=0.2, user_effort=0.3, execution_time=0.3, cost=0.1,
                 reversibility=0.8, reliability=0.6, maintainability=0.6,
                 risk_of_failure=0.3, unnecessary_complexity=0.1),
        ),
        _mk(
            "automation", StrategyCategory.AUTOMATION,
            "Automate the underlying task",
            "Identify the repeatable core of the task and script/tool it rather than doing it by hand.",
            ["Identify the repeatable core operation", "Implement it as a script or tool call",
             "Verify output"],
            ["python", "terminal"],
            dict(correctness=0.8, success_probability=0.75, goal_value=0.85,
                 implementation_effort=0.35, user_effort=0.15, execution_time=0.2, cost=0.1,
                 reversibility=0.8, reliability=0.8, maintainability=0.75,
                 risk_of_failure=0.25, unnecessary_complexity=0.2),
        ),
        _mk(
            "existing-tool", StrategyCategory.EXISTING_TOOL,
            "Use an existing tool/library/service",
            "Check whether existing software already solves this before building anything custom.",
            ["Search for an existing solution", "Evaluate fit", "Integrate/use it"],
            ["search", "terminal"],
            dict(correctness=0.75, success_probability=0.7, goal_value=0.8,
                 implementation_effort=0.2, user_effort=0.2, execution_time=0.2, cost=0.1,
                 reversibility=0.8, reliability=0.75, maintainability=0.7,
                 risk_of_failure=0.3, unnecessary_complexity=0.15),
        ),
    ]


_TEMPLATES = {
    "bulk_file_operation": _bulk_file_strategies,
    "calculation": _calculation_strategies,
    "information_lookup": _lookup_strategies,
    "generic": _generic_strategies,
}


def generate_strategies_heuristic(intent: IntentAnalysis) -> list[Strategy]:
    shape = _detect_shape(intent)
    return _TEMPLATES[shape](intent)


class _StrategyList(_BaseModel):
    strategies: list[Strategy] = []


_LLM_SYSTEM_PROMPT = """\
You are FORGE's strategy generator. Given the user's actual objective and the names of the template
strategies already proposed, suggest ONLY additional materially different strategies (not a rewording
of an existing one) if a genuinely better category applies (e.g. "eliminate the problem entirely" or
"delegate to a subagent"). If no additional distinct strategy adds value, return an empty list.
Each strategy needs a unique `id`, a `category`, `name`, `description`, `steps`, `required_tools`,
and `scores` (all StrategyScores fields in [0,1], where for cost-type fields — implementation_effort,
user_effort, execution_time, cost, risk_of_failure, unnecessary_complexity — higher means WORSE).
"""


async def generate_strategies(
    intent: IntentAnalysis,
    *,
    evidence: Optional[list[ResearchFinding]] = None,
    capabilities: Optional[CapabilityRegistry] = None,
    provider: Optional[ModelProvider] = None,
    minimum: int = 3,
) -> list[Strategy]:
    strategies = generate_strategies_heuristic(intent)

    if provider is not None and provider.name != "mock":
        existing_names = ", ".join(s.name for s in strategies)
        try:
            extra = await provider.generate_structured(
                system=_LLM_SYSTEM_PROMPT,
                messages=[{
                    "role": "user",
                    "content": f"Objective: {intent.actual_objective}\nExisting strategies: {existing_names}",
                }],
                schema=_StrategyList,
            )
            existing_ids = {s.id for s in strategies}
            for s in extra.strategies:
                if s.id not in existing_ids:
                    strategies.append(s)
                    existing_ids.add(s.id)
        except Exception:  # noqa: BLE001 — heuristic strategies are sufficient on their own
            pass

    while len(strategies) < minimum:
        # Guarantee the >=3 contract even for shapes with fewer templates.
        idx = len(strategies)
        strategies.append(_mk(
            f"fallback-{idx}", StrategyCategory.DIRECT, f"Alternative approach {idx + 1}",
            "Generic fallback route generated to satisfy the minimum-route requirement.",
            ["Address the objective directly"], [], dict(),
        ))
    return strategies
