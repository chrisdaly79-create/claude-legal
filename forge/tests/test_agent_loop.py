"""End-to-end orchestrator behavior: research triggers, tool preference, failed-strategy
recovery, and adversarial validation catching a self-certified-but-wrong result."""
from __future__ import annotations

import pytest

from forge.memory.store import MemoryStore
from forge.orchestrator import Orchestrator
from forge.providers.base import GenerationResult, ModelProvider, ToolCall
from forge.reasoning.gaps import find_gaps
from forge.reasoning.intent import heuristic_intent
from forge.reasoning.premise import heuristic_audit
from forge.reasoning.validator import heuristic_validate
from forge.schemas import (
    ActionClass, DepthLevel, ExecutionPlan, ExecutionResult, Strategy, StrategyCategory,
    StrategyScores, ToolCallRecord,
)


class ScriptedProvider(ModelProvider):
    """Test double: replays a scripted sequence of tool_loop responses."""

    name = "scripted"

    def __init__(self, tool_loop_script: list[GenerationResult]):
        super().__init__(model="scripted")
        self._script = tool_loop_script
        self.calls = 0

    async def generate(self, system, messages, *, temperature=0.2, max_tokens=2048) -> GenerationResult:
        return GenerationResult(text="unused")

    async def generate_structured(self, system, messages, schema, *, temperature=0.0, max_retries=2):
        raise NotImplementedError("not exercised at STANDARD depth")

    async def tool_loop(self, system, messages, tools, *, temperature=0.2, max_tokens=2048) -> GenerationResult:
        result = self._script[min(self.calls, len(self._script) - 1)]
        self.calls += 1
        return result


# ── Research trigger (unit-level, deterministic) ────────────────────────
def test_current_info_request_triggers_research():
    intent = heuristic_intent("What is the newest stable version of the requests library?")
    premises = heuristic_audit(intent)
    from forge.reasoning.frame_breaker import evaluate_frame
    frame = evaluate_frame(intent, premises)
    gap = find_gaps(intent, premises, frame)
    assert gap.requires_research is True
    assert gap.queries


# ── Tool preference: exact computation beats mental math ────────────────
@pytest.mark.asyncio
async def test_calculation_request_prefers_python_tool_execution(settings, tmp_path):
    script = [
        GenerationResult(text="", tool_calls=[ToolCall(name="python", arguments={"code": "print(2 ** 10)"})]),
        GenerationResult(text="The result is 1024.", tool_calls=[]),
    ]
    provider = ScriptedProvider(script)
    orch = Orchestrator(settings, provider, memory=MemoryStore(settings.memory_db))

    response = await orch.run(
        "Calculate a complex statistical result from this dataset: 2 to the 10th power.",
        depth=DepthLevel.STANDARD,
    )

    assert response.strategy_comparison is not None
    top_category = response.strategy_comparison.strategies[0].category
    assert top_category in (StrategyCategory.CLI, StrategyCategory.DIRECT, StrategyCategory.EXISTING_TOOL)
    assert response.execution is not None
    assert any(tc.tool == "python" for tc in response.execution.tool_calls) or "1024" in response.answer


# ── Failed strategy -> diagnose and try an alternative, not repeat forever ─
@pytest.mark.asyncio
async def test_failed_strategy_triggers_fallback_to_alternative(settings):
    script = [
        # First strategy attempt: issue one command that will fail.
        GenerationResult(text="", tool_calls=[ToolCall(name="terminal", arguments={"command": "false"})]),
        GenerationResult(text="that failed", tool_calls=[]),
        # Any subsequent strategy attempt (if it also needs tools): succeed immediately.
        GenerationResult(text="done", tool_calls=[]),
    ]
    provider = ScriptedProvider(script)
    memory = MemoryStore(settings.memory_db)
    orch = Orchestrator(settings, provider, memory=memory)

    response = await orch.run("Please help me convert this document format.", depth=DepthLevel.STANDARD)

    assert response.turns_used >= 2, "should have retried at least one alternative strategy after the first failed"
    assert response.execution is not None
    assert response.execution.success is True, "should end on a successful strategy, not the failed first one"

    first_strategy_name = response.strategy_comparison.strategies[0].name
    failures = memory.past_failures_for(first_strategy_name)
    assert failures, "the failed first strategy should be recorded in failure memory"


# ── Adversarial validator does not trust the executor's self-certified success ─
def test_validator_catches_surface_only_answer_despite_claimed_success():
    intent = heuristic_intent(
        "I need to manually rename 50,000 image files. Tell me the fastest keyboard shortcuts."
    )
    assert intent.xy_problem_detected  # precondition for this check to engage

    direct_strategy = Strategy(
        id="direct-manual", category=StrategyCategory.DIRECT, name="Do it manually",
        description="", scores=StrategyScores(),
    )
    # Executor *claims* success — the validator must not simply trust that.
    fabricated_result = ExecutionResult(
        plan=ExecutionPlan(strategy_id="direct-manual", steps=[]),
        tool_calls=[], output="Here are keyboard shortcuts...", success=True,
    )

    validation = heuristic_validate(intent, direct_strategy, fabricated_result)
    assert validation.passed is False
    assert any("surface question" in i.question for i in validation.issues)


def test_validator_flags_ignored_tool_error():
    intent = heuristic_intent("Summarize this file for me.")
    strategy = Strategy(id="s", category=StrategyCategory.AUTOMATION, name="s", description="", scores=StrategyScores())
    result = ExecutionResult(
        plan=ExecutionPlan(strategy_id="s", steps=[]),
        tool_calls=[ToolCallRecord(tool="file_read", input={}, action_class=ActionClass.READ_ONLY, error="not found")],
        output="Summary produced anyway.",
        success=True,  # incorrectly claims success despite the tool error above
    )
    validation = heuristic_validate(intent, strategy, result)
    assert any("ignored" in i.question.lower() for i in validation.issues)


# ── Full smoke run on the mock provider (offline, plan-only) ────────────
@pytest.mark.asyncio
async def test_end_to_end_run_produces_at_least_three_strategies(settings):
    from forge.providers.mock import MockProvider

    orch = Orchestrator(settings, MockProvider(), memory=MemoryStore(settings.memory_db))
    response = await orch.run("Help me organize my project files.", depth=DepthLevel.STANDARD)
    assert response.strategy_comparison is not None
    assert len(response.strategy_comparison.strategies) >= 3
    assert response.answer
