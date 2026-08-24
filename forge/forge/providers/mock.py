"""Deterministic offline provider.

No network calls. Used as the default fallback so the pipeline (and the test
suite) runs without any local model server configured — the reasoning layer's
heuristic fast-paths do the real work; this provider exists so the *plumbing*
(structured generation, tool loops) never crashes for lack of a live model.
"""
from __future__ import annotations

from typing import Type, TypeVar

from pydantic import BaseModel

from .base import GenerationResult, ModelProvider, ToolSpec

T = TypeVar("T", bound=BaseModel)


def _minimal_value(prop_schema: dict, defs: dict):
    if "$ref" in prop_schema:
        ref_name = prop_schema["$ref"].split("/")[-1]
        return _minimal_instance(defs.get(ref_name, {}), defs)
    if "enum" in prop_schema:
        return prop_schema["enum"][0]
    t = prop_schema.get("type")
    if t == "string":
        return ""
    if t == "integer":
        return 0
    if t == "number":
        return 0.0
    if t == "boolean":
        return False
    if t == "array":
        return []
    if t == "object":
        return {}
    if "anyOf" in prop_schema:
        for opt in prop_schema["anyOf"]:
            if opt.get("type") != "null":
                return _minimal_value(opt, defs)
        return None
    return None


def _minimal_instance(schema: dict, defs: dict) -> dict:
    out = {}
    for name in schema.get("required", []):
        prop = schema.get("properties", {}).get(name, {})
        out[name] = _minimal_value(prop, defs)
    return out


class MockProvider(ModelProvider):
    name = "mock"

    def __init__(self, model: str = "mock-offline"):
        super().__init__(model)

    async def generate(
        self, system, messages, *, temperature: float = 0.2, max_tokens: int = 2048
    ) -> GenerationResult:
        last_user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        return GenerationResult(text=f"[mock provider — no live model configured] echo: {last_user[:200]}")

    async def generate_structured(
        self, system, messages, schema: Type[T], *, temperature: float = 0.0, max_retries: int = 2
    ) -> T:
        full_schema = schema.model_json_schema()
        defs = full_schema.get("$defs", {})
        data = _minimal_instance(full_schema, defs)
        return schema.model_validate(data)

    async def tool_loop(
        self, system, messages, tools: list[ToolSpec], *, temperature: float = 0.2, max_tokens: int = 2048
    ) -> GenerationResult:
        return GenerationResult(text="[mock provider — no tool calls issued]", tool_calls=[])

    async def health_check(self) -> tuple[bool, str]:
        return True, "mock provider always available (offline, no reasoning quality)"
