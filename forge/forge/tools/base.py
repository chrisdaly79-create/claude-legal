"""Tool interface: every capability FORGE can invoke implements this contract."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from ..schemas import ActionClass

logger = logging.getLogger("forge.tools")


class ToolResult(BaseModel):
    ok: bool
    output: Any = None
    error: str = ""
    duration_s: float = 0.0


class Tool(ABC):
    name: str
    description: str
    input_schema: dict[str, Any] = {"type": "object", "properties": {}}
    timeout_s: float = 30.0
    default_action_class: ActionClass = ActionClass.READ_ONLY

    @abstractmethod
    async def run(self, **kwargs) -> ToolResult:
        ...

    def classify(self, **kwargs) -> ActionClass:
        """Override for tools whose risk depends on the arguments (e.g. terminal)."""
        return self.default_action_class

    async def __call__(self, **kwargs) -> ToolResult:
        start = time.monotonic()
        try:
            result = await self.run(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.exception("tool %s raised", self.name)
            result = ToolResult(ok=False, error=f"{type(exc).__name__}: {exc}")
        result.duration_s = time.monotonic() - start
        logger.info(
            "tool=%s ok=%s duration=%.3fs args=%s",
            self.name, result.ok, result.duration_s, _safe_repr(kwargs),
        )
        return result

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "parameters": self.input_schema}


def _safe_repr(kwargs: dict) -> str:
    try:
        s = str(kwargs)
    except Exception:  # noqa: BLE001
        return "<unrepresentable>"
    return s[:300]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def specs(self) -> list[dict[str, Any]]:
        return [t.spec() for t in self._tools.values()]

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __iter__(self):
        return iter(self._tools.values())
