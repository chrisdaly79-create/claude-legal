"""Ollama provider — the default local backend.

Uses Ollama's /api/chat endpoint, which supports native tool calling and a
`format` JSON-schema constraint for structured output on capable models.
"""
from __future__ import annotations

from typing import Type, TypeVar

import httpx
from pydantic import BaseModel

from .base import GenerationResult, ModelProvider, ProviderError, ToolCall, ToolSpec
from ._structured import extract_json_object, generate_structured_via_text

T = TypeVar("T", bound=BaseModel)


class OllamaProvider(ModelProvider):
    name = "ollama"

    def __init__(self, model: str, base_url: str = "http://localhost:11434", timeout: float = 120.0):
        super().__init__(model)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def _chat(self, payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(f"{self.base_url}/api/chat", json=payload)
            except httpx.HTTPError as exc:
                raise ProviderError(f"Ollama unreachable at {self.base_url}: {exc}") from exc
        if resp.status_code != 200:
            raise ProviderError(f"Ollama error {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    async def generate(
        self,
        system: str,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> GenerationResult:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        data = await self._chat(payload)
        msg = data.get("message", {})
        return GenerationResult(
            text=msg.get("content", ""),
            raw=data,
            prompt_tokens=data.get("prompt_eval_count", 0),
            completion_tokens=data.get("eval_count", 0),
        )

    async def generate_structured(
        self,
        system: str,
        messages: list[dict[str, str]],
        schema: Type[T],
        *,
        temperature: float = 0.0,
        max_retries: int = 2,
    ) -> T:
        payload_schema = schema.model_json_schema()

        async def _once(sys_txt: str, msgs: list[dict[str, str]]):
            payload = {
                "model": self.model,
                "messages": [{"role": "system", "content": sys_txt}, *msgs],
                "stream": False,
                "format": payload_schema,
                "options": {"temperature": temperature},
            }
            return await self._chat(payload)

        try:
            data = await _once(system, messages)
            content = data.get("message", {}).get("content", "")
            parsed = extract_json_object(content)
            return schema.model_validate(parsed)
        except Exception:
            # Fall back to prompt-based JSON extraction with retries — some
            # models / Ollama versions don't honor `format` for nested schemas.
            return await generate_structured_via_text(
                self.generate, system, messages, schema,
                temperature=temperature, max_retries=max_retries,
            )

    async def tool_loop(
        self,
        system: str,
        messages: list[dict[str, str]],
        tools: list[ToolSpec],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> GenerationResult:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ],
        }
        data = await self._chat(payload)
        msg = data.get("message", {})
        calls = []
        for tc in msg.get("tool_calls", []) or []:
            fn = tc.get("function", {})
            calls.append(ToolCall(name=fn.get("name", ""), arguments=fn.get("arguments", {}) or {}))
        return GenerationResult(text=msg.get("content", ""), tool_calls=calls, raw=data)

    async def list_models(self) -> list[str]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                resp = await client.get(f"{self.base_url}/api/tags")
            except httpx.HTTPError:
                return []
        if resp.status_code != 200:
            return []
        return [m.get("name", "") for m in resp.json().get("models", [])]
