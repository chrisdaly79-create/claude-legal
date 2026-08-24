from __future__ import annotations

from ..config import Settings
from .anthropic import AnthropicProvider
from .base import GenerationResult, ModelProvider, ProviderError, ToolCall, ToolSpec
from .mock import MockProvider
from .ollama import OllamaProvider
from .openai_compatible import OpenAICompatibleProvider
from .openrouter import OpenRouterProvider

__all__ = [
    "ModelProvider", "ProviderError", "GenerationResult", "ToolCall", "ToolSpec",
    "OllamaProvider", "OpenAICompatibleProvider", "AnthropicProvider", "OpenRouterProvider",
    "MockProvider", "build_provider",
]


def build_provider(settings: Settings, *, model: str | None = None, provider_name: str | None = None) -> ModelProvider:
    name = (provider_name or settings.provider or "mock").lower()
    mdl = model or settings.model

    if name == "ollama":
        return OllamaProvider(model=mdl, base_url=settings.ollama_base_url)
    if name in {"openai_compatible", "openai-compatible", "local"}:
        return OpenAICompatibleProvider(
            model=mdl, base_url=settings.openai_compatible_base_url, api_key=settings.openai_compatible_api_key
        )
    if name == "anthropic":
        return AnthropicProvider(model=mdl, api_key=settings.anthropic_api_key)
    if name == "openrouter":
        return OpenRouterProvider(model=mdl, api_key=settings.openrouter_api_key)
    if name == "mock":
        return MockProvider(model=mdl or "mock-offline")
    raise ProviderError(f"Unknown provider: {name!r}")
