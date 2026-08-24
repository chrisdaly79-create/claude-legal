"""Executor: runs a tool call through permission gating and produces a ToolCallRecord."""
from __future__ import annotations

import logging
import time

from ..schemas import ActionClass, ExecutionPlan, ExecutionResult, Strategy, ToolCallRecord
from ..tools.base import ToolRegistry
from .permissions import PermissionDenied, PermissionGate

logger = logging.getLogger("forge.executor")


class Executor:
    def __init__(self, registry: ToolRegistry, gate: PermissionGate):
        self.registry = registry
        self.gate = gate

    async def call_tool(self, tool_name: str, arguments: dict, *, confirmed: bool = False) -> ToolCallRecord:
        start = time.monotonic()
        tool = self.registry.get(tool_name)
        if tool is None:
            return ToolCallRecord(
                tool=tool_name, input=arguments, action_class=ActionClass.READ_ONLY,
                error=f"unknown tool: {tool_name}", duration_s=time.monotonic() - start,
            )

        action_class = tool.classify(**arguments)
        try:
            self.gate.check(action_class, confirmed=confirmed)
        except PermissionDenied as exc:
            logger.warning("permission denied: %s", exc)
            return ToolCallRecord(
                tool=tool_name, input=arguments, action_class=action_class,
                error=str(exc), duration_s=time.monotonic() - start,
            )

        result = await tool(**arguments)
        return ToolCallRecord(
            tool=tool_name, input=arguments, action_class=action_class,
            output=result.output, error=result.error or None,
            duration_s=time.monotonic() - start,
        )

    async def execute_plan(self, strategy: Strategy, plan: ExecutionPlan, tool_calls: list[tuple[str, dict]]) -> ExecutionResult:
        records: list[ToolCallRecord] = []
        for tool_name, args in tool_calls:
            record = await self.call_tool(tool_name, args)
            records.append(record)
            if record.error and record.action_class in {ActionClass.DESTRUCTIVE}:
                # A denied/failed destructive step halts the plan rather than continuing blind.
                break
        success = all(r.error is None for r in records) if records else True
        output = "\n".join(str(r.output) for r in records if r.output is not None)
        return ExecutionResult(
            plan=plan, tool_calls=records, output=output, success=success,
            error=None if success else "one or more tool calls failed",
        )
