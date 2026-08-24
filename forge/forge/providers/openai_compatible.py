"""Provider for any OpenAI-compatible /v1/chat/completions endpoint
(LM Studio, vLLM, llama.cpp server, text-generation-webui, etc.)."""
from __future__ import annotations

from typing import Type, TypeVar

import httpx
from pydantic import BaseModel

from .base import GenerationResult, ModelProvider, ProviderError, ToolCall, ToolSpec
from ._structured import generate_structured_via_text

T = TypeVar("T", bound=BaseModel)


class OpenAICompatibleProvider(ModelProvider):
    name = "openai_compatible"

    def __init__(self, model: str, base_url: str, api_key: str = "", timeout: float = 120.0):
        super().__init__(model)
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    async def _post(self, payload: dict) -> dict:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/chat/completions", json=payload, headers=self._headers()
                )
            except httpx.HTTPError as exc:
                raise ProviderError(f"OpenAI-compatible endpoint unreachable: {exc}") from exc
        if resp.status_code != 200:
            raise ProviderError(f"OpenAI-compatible error {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    async def generate(
        self, system, messages, *, temperature: float = 0.2, max_tokens: int = 2048
    ) -> GenerationResult:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        data = await self._post(payload)
        choice = (data.get("choices") or [{}])[0]
        content = choice.get("message", {}).get("content", "") or ""
        usage = data.get("usage", {})
        return GenerationResult(
            text=content, raw=data,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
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
            "messages": [{"role": "system", "content": system}, *messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "tools": [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                for t in tools
            ],
        }
        data = await self._post(payload)
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message", {})
        calls = []
        for tc in msg.get("tool_calls", []) or []:
            fn = tc.get("function", {})
            import json as _json
            try:
                args = _json.loads(fn.get("arguments", "{}"))
            except Exception:
                args = {}
            calls.append(ToolCall(name=fn.get("name", ""), arguments=args, id=tc.get("id", "")))
        return GenerationResult(text=msg.get("content") or "", tool_calls=calls, raw=data)
