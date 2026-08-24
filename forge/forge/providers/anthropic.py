"""Anthropic Messages API adapter (optional remote provider)."""
from __future__ import annotations

from typing import Type, TypeVar

import httpx
from pydantic import BaseModel

from .base import GenerationResult, ModelProvider, ProviderError, ToolCall, ToolSpec
from ._structured import generate_structured_via_text

T = TypeVar("T", bound=BaseModel)

_API_URL = "https://api.anthropic.com/v1/messages"
_API_VERSION = "2023-06-01"


class AnthropicProvider(ModelProvider):
    name = "anthropic"

    def __init__(self, model: str, api_key: str, timeout: float = 120.0):
        super().__init__(model)
        if not api_key:
            raise ProviderError("ANTHROPIC_API_KEY not set")
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": _API_VERSION,
            "content-type": "application/json",
        }

    async def _post(self, payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(_API_URL, json=payload, headers=self._headers())
            except httpx.HTTPError as exc:
                raise ProviderError(f"Anthropic API unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise ProviderError(f"Anthropic error {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    async def generate(
        self, system, messages, *, temperature: float = 0.2, max_tokens: int = 2048
    ) -> GenerationResult:
        payload = {
            "model": self.model,
            "system": system,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        data = await self._post(payload)
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        usage = data.get("usage", {})
        return GenerationResult(
            text=text, raw=data,
            prompt_tokens=usage.get("input_tokens", 0),
            completion_tokens=usage.get("output_tokens", 0),
        )

    async def generate_structured(
        self, system, messages, schema: Type[T], *, temperature: float = 0.0, max_retries: int = 2
    ) -> T:
        return await generate_structured_via_text(
            self.generate, system, messages, schema, temperature=temperature, max_retries=max_retries
        )

    async def tool_loop(
        self, system, messages, tools: list[ToolSpec], *, temperature: float = 0.2, max_tokens: int = 2048
    ) -> GenerationResult:
        payload = {
            "model": self.model,
            "system": system,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "tools": [{"name": t.name, "description": t.description, "input_schema": t.parameters} for t in tools],
        }
        data = await self._post(payload)
        text_parts, calls = [], []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text_parts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                calls.append(ToolCall(name=block.get("name", ""), arguments=block.get("input", {}), id=block.get("id", "")))
        return GenerationResult(text="".join(text_parts), tool_calls=calls, raw=data)
