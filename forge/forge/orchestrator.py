"""Orchestrator: the main autonomous decision loop.

USER REQUEST -> INTENT -> PREMISE AUDIT -> FRAME BREAK -> INFO GAPS ->
RESEARCH -> >=3 STRATEGIES -> SELECT -> EXECUTE -> ADVERSARIAL VALIDATE ->
CORRECT IF NEEDED -> FINAL OUTPUT

Every stage is a plain typed function/class from `forge.reasoning`; this
module's only job is sequencing them under budget/turn/loop limits.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from . import prompts
from .capabilities import detect_capabilities
from .config import Settings
from .execution.executor import Executor
from .execution.permissions import PermissionGate, PermissionProfile
from .memory.store import MemoryStore
from .providers.base import ModelProvider, ToolSpec
from .reasoning import (
    audit_premises, evaluate_frame, find_gaps, generate_strategies,
    heuristic_audit, heuristic_intent, select_strategy, validate,
)
from .reasoning.intent import analyze_intent
from .research.controller import ResearchController
from .schemas import (
    AgentResponse, CapabilityRegistry, DepthLevel, Evidence, ExecutionPlan, ExecutionResult,
    IntentAnalysis, ResearchFinding, Strategy, ToolCallRecord,
)
from .tools import ToolRegistry, build_registry

logger = logging.getLogger("forge.orchestrator")

_DEPTH_MAX_TURNS = {DepthLevel.FAST: 1, DepthLevel.STANDARD: 2, DepthLevel.DEEP: 3, DepthLevel.MAX: 5}
_DEPTH_MIN_STRATEGIES = {DepthLevel.FAST: 3, DepthLevel.STANDARD: 3, DepthLevel.DEEP: 4, DepthLevel.MAX: 5}
_MAX_TOOL_LOOP_ITERS = 8


class BudgetExceeded(RuntimeError):
    pass


class Orchestrator:
    def __init__(
        self,
        settings: Settings,
        provider: ModelProvider,
        *,
        validator_provider: Optional[ModelProvider] = None,
        registry: Optional[ToolRegistry] = None,
        memory: Optional[MemoryStore] = None,
    ):
        self.settings = settings
        self.provider = provider
        self.validator_provider = validator_provider or provider
        self.registry = registry or build_registry(settings)
        self.memory = memory or MemoryStore(settings.memory_db)
        self.gate = PermissionGate(PermissionProfile(settings.permission_profile))
        self.executor = Executor(self.registry, self.gate)
        self.research_controller = ResearchController(settings)

        self.model_calls_used = 0
        self.tool_calls_used = 0

    async def capabilities(self) -> CapabilityRegistry:
        return await detect_capabilities(self.settings)

    def _reasoning_provider(self, depth: DepthLevel) -> Optional[ModelProvider]:
        """FAST/STANDARD stay heuristic-only (deterministic, no model round-trips);
        DEEP/MAX let the LLM augment/refine the heuristic pipeline."""
        if depth in (DepthLevel.DEEP, DepthLevel.MAX) and self.provider.name != "mock":
            return self.provider
        return None

    async def _tick_model_call(self) -> None:
        self.model_calls_used += 1
        if self.model_calls_used > self.settings.max_model_calls:
            raise BudgetExceeded(f"max_model_calls ({self.settings.max_model_calls}) exceeded")

    async def run(self, request: str, *, depth: DepthLevel = DepthLevel.STANDARD) -> AgentResponse:
        start = time.monotonic()
        budget_exhausted = False
        loop_detected = False
        max_turns = _DEPTH_MAX_TURNS[depth]
        min_strategies = _DEPTH_MIN_STRATEGIES[depth]
        reasoning_provider = self._reasoning_provider(depth)

        # ── Intent -> Premises -> Frame ─────────────────────────────────
        if reasoning_provider is not None:
            intent = await analyze_intent(request, provider=reasoning_provider)
            self.model_calls_used += 1
        else:
            intent = heuristic_intent(request)

        premises = await audit_premises(intent, provider=reasoning_provider) if reasoning_provider else heuristic_audit(intent)
        frame = evaluate_frame(intent, premises)

        # ── Information gaps -> research ────────────────────────────────
        gap = find_gaps(intent, premises, frame)
        if depth == DepthLevel.FAST:
            gap.requires_research = False
        evidence: list[ResearchFinding] = []
        if gap.requires_research and time.monotonic() - start < self.settings.max_seconds:
            evidence = await self.research_controller.research(gap)

        # ── Strategy generation + selection ─────────────────────────────
        capabilities = await self.capabilities()
        strategy_provider = reasoning_provider
        strategies = await generate_strategies(
            intent, evidence=evidence, capabilities=capabilities,
            provider=strategy_provider, minimum=min_strategies,
        )
        self._penalize_known_failures(strategies)
        comparison = select_strategy(strategies, self.settings.selector_weights)

        # ── Execute -> validate, retrying across ranked strategies ──────
        turns = 0
        execution: Optional[ExecutionResult] = None
        validation = None
        selected_strategy: Optional[Strategy] = None

        for candidate in comparison.strategies:
            elapsed = time.monotonic() - start
            if turns >= max_turns:
                break
            if elapsed >= self.settings.max_seconds:
                budget_exhausted = True
                break
            if self.tool_calls_used >= self.settings.max_tool_calls or self.model_calls_used >= self.settings.max_model_calls:
                budget_exhausted = True
                break

            turns += 1
            selected_strategy = candidate
            execution, loop_hit = await self._execute_strategy(candidate, intent)
            loop_detected = loop_detected or loop_hit

            validator_provider = self.validator_provider if depth in (DepthLevel.DEEP, DepthLevel.MAX) else None
            validation = await validate(intent, candidate, execution, evidence=evidence, provider=validator_provider)
            if validator_provider is not None:
                self.model_calls_used += 1

            if execution.success:
                self.memory.record_success(candidate.name, summary=f"{intent.actual_objective} -> {execution.output[:200]}")
            else:
                self.memory.record_failure(
                    candidate.name, reason_selected=comparison.rationale[:300],
                    error=execution.error or "", correction=validation.corrective_action or "",
                )

            if validation.passed:
                break
            logger.info("strategy %s failed validation, trying next candidate", candidate.name)

        response = self._build_response(
            request=request, intent=intent, premises=premises, frame=frame,
            comparison=comparison, execution=execution, validation=validation,
            evidence=evidence, depth=depth, turns=turns,
            budget_exhausted=budget_exhausted, loop_detected=loop_detected,
            elapsed_s=time.monotonic() - start,
        )
        return response

    def _penalize_known_failures(self, strategies: list[Strategy]) -> None:
        for s in strategies:
            past = self.memory.past_failures_for(s.name)
            if past:
                s.scores.risk_of_failure = min(1.0, s.scores.risk_of_failure + 0.15 * len(past))

    async def _execute_strategy(self, strategy: Strategy, intent: IntentAnalysis) -> tuple[ExecutionResult, bool]:
        plan = ExecutionPlan(strategy_id=strategy.id, steps=strategy.steps, tool_calls_planned=strategy.required_tools)

        if self.provider.name == "mock" or not strategy.required_tools:
            summary = f"[plan — no live model configured to drive tool execution]\n{strategy.description}\nSteps:\n" + "\n".join(f"- {s}" for s in strategy.steps)
            return ExecutionResult(plan=plan, tool_calls=[], output=summary, success=True), False

        tool_specs = [
            ToolSpec(**t.spec()) for t in self.registry.all() if t.name in strategy.required_tools
        ]
        messages = [{
            "role": "user",
            "content": (
                f"Objective: {intent.actual_objective}\n"
                f"Execute this strategy using the available tools: {strategy.description}\n"
                f"Suggested steps:\n" + "\n".join(f"- {s}" for s in strategy.steps) +
                "\nCall tools as needed. When done, reply with a final summary and no further tool calls."
            ),
        }]
        records: list[ToolCallRecord] = []
        recent_calls: list[str] = []
        loop_detected = False
        final_text = ""

        for _ in range(_MAX_TOOL_LOOP_ITERS):
            if self.tool_calls_used >= self.settings.max_tool_calls or self.model_calls_used >= self.settings.max_model_calls:
                final_text = final_text or "stopped: budget exhausted"
                break
            try:
                result = await self.provider.tool_loop(system=prompts.load("system"), messages=messages, tools=tool_specs)
            except Exception as exc:  # noqa: BLE001
                records.append(ToolCallRecord(tool="<provider>", input={}, error=str(exc)))
                break
            self.model_calls_used += 1

            if not result.tool_calls:
                final_text = result.text
                break

            for tc in result.tool_calls:
                call_signature = f"{tc.name}:{sorted(tc.arguments.items())}"
                recent_calls.append(call_signature)
                if recent_calls[-3:] == [call_signature] * 3:
                    loop_detected = True
                    final_text = "stopped: repeated identical tool call 3x (loop detected)"
                    break

                record = await self.executor.call_tool(tc.name, tc.arguments)
                records.append(record)
                self.tool_calls_used += 1
                messages.append({"role": "assistant", "content": f"[called {tc.name}({tc.arguments})]"})
                messages.append({
                    "role": "user",
                    "content": f"Tool result: ok={record.error is None} output={str(record.output)[:1000]} error={record.error}",
                })
            if loop_detected:
                break
        else:
            final_text = final_text or "stopped: max tool-loop iterations reached"

        success = all(r.error is None for r in records) if records else bool(final_text)
        return (
            ExecutionResult(plan=plan, tool_calls=records, output=final_text, success=success,
                             error=None if success else "one or more tool calls failed"),
            loop_detected,
        )

    def _build_response(
        self, *, request: str, intent: IntentAnalysis, premises, frame, comparison,
        execution: Optional[ExecutionResult], validation, evidence: list[ResearchFinding],
        depth: DepthLevel, turns: int, budget_exhausted: bool, loop_detected: bool, elapsed_s: float,
    ) -> AgentResponse:
        correction = None
        if intent.proposed_method_defective and intent.correction:
            correction = intent.correction
        elif premises.has_material_defect:
            f = premises.defective_findings[0]
            correction = f"'{f.premise}' is false: {f.reason}"

        answer = execution.output if execution else "No execution occurred."
        actions = list(comparison.strategies[0].steps) if comparison.strategies else []

        evidence_out: list[Evidence] = []
        for finding in evidence:
            for claim in finding.synthesized_claims:
                evidence_out.extend(claim.evidence)

        return AgentResponse(
            correction=correction, answer=answer, actions=actions, evidence=evidence_out,
            intent=intent, premises=premises, frame=frame, strategy_comparison=comparison,
            execution=execution, validation=validation, depth=depth, turns_used=turns,
            tool_calls_used=self.tool_calls_used, model_calls_used=self.model_calls_used,
            elapsed_s=elapsed_s, budget_exhausted=budget_exhausted, loop_detected=loop_detected,
        )


def format_response(response: AgentResponse) -> str:
    """Render the output contract: CRITICAL CORRECTION (if any) / ANSWER / ACTIONS / EVIDENCE (if any)."""
    lines: list[str] = []
    if response.correction:
        lines += ["CRITICAL CORRECTION", response.correction, ""]
    lines += ["ANSWER", response.answer.strip() or "(no output)", ""]
    if response.actions:
        lines += ["ACTIONS", *[f"- {a}" for a in response.actions], ""]
    if response.evidence:
        lines += ["EVIDENCE"]
        for ev in response.evidence[:8]:
            lines.append(f"- {ev.source_title or ev.url} ({ev.url}) [{ev.confidence.value}]")
    return "\n".join(lines).strip()
