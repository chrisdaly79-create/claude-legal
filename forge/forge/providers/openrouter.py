"""OpenRouter adapter — OpenAI-compatible API surface, different base URL/auth."""
from __future__ import annotations

from .base import ProviderError
from .openai_compatible import OpenAICompatibleProvider

_OPENROUTER_BASE = "https://openrouter.ai/api/v1"


class OpenRouterProvider(OpenAICompatibleProvider):
    name = "openrouter"

    def __init__(self, model: str, api_key: str, timeout: float = 120.0):
        if not api_key:
            raise ProviderError("OPENROUTER_API_KEY not set")
        super().__init__(model=model, base_url=_OPENROUTER_BASE, api_key=api_key, timeout=timeout)

    def _headers(self) -> dict:
        headers = super()._headers()
        headers["HTTP-Referer"] = "https://github.com/forge-agent"
        headers["X-Title"] = "FORGE"
        return headers
