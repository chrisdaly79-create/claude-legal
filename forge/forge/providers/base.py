"""Provider-agnostic model backend abstraction.

All reasoning stages talk to a `ModelProvider`, never to a specific vendor
SDK. Swapping models is a config change (FORGE_PROVIDER / FORGE_MODEL),
never a code change.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    name: str
    arguments: dict[str, Any]
    id: str = ""


class GenerationResult(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = []
    raw: Any = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


class ProviderError(RuntimeError):
    """Raised when a provider fails to produce a usable response."""


class ModelProvider(ABC):
    """Abstract model backend. Concrete adapters implement these three verbs."""

    name: str = "base"

    def __init__(self, model: str):
        self.model = model

    @abstractmethod
    async def generate(
        self,
        system: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> GenerationResult:
        """Free-form text generation."""

    @abstractmethod
    async def generate_structured(
        self,
        system: str,
        messages: list[dict[str, str]],
        schema: Type[T],
        *,
        temperature: float = 0.0,
        max_retries: int = 2,
    ) -> T:
        """Generate output validated against a pydantic schema, retrying on malformed JSON."""

    @abstractmethod
    async def tool_loop(
        self,
        system: str,
        messages: list[dict[str, str]],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> GenerationResult:
        """One turn of native tool-calling: returns text and/or requested tool calls."""

    async def health_check(self) -> tuple[bool, str]:
        """Best-effort reachability check. Returns (ok, detail)."""
        try:
            result = await self.generate(
                system="Reply with exactly: OK",
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=8,
            )
            return True, result.text.strip()[:40]
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)
