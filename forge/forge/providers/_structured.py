"""Shared helper: turn raw model text into a validated pydantic object, with retries."""
from __future__ import annotations

import json
import re
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from .base import GenerationResult, ProviderError

T = TypeVar("T", bound=BaseModel)

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


def extract_json_object(text: str) -> dict:
    text = text.strip()
    # Strip markdown code fences if present.
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = _JSON_BLOCK_RE.search(text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass
    raise ProviderError(f"Could not parse JSON from model output: {text[:200]!r}")


def schema_instructions(schema: Type[BaseModel]) -> str:
    schema_json = json.dumps(schema.model_json_schema(), indent=2)
    return (
        "Respond with ONLY a single JSON object matching this JSON Schema. "
        "No prose, no markdown fences, no commentary before or after.\n\n"
        f"SCHEMA:\n{schema_json}"
    )


async def generate_structured_via_text(
    generate_fn,
    system: str,
    messages: list[dict[str, str]],
    schema: Type[T],
    *,
    temperature: float,
    max_retries: int,
) -> T:
    """Fallback structured-output strategy for providers with no native JSON mode:
    ask for JSON in the prompt, parse, validate, and retry with the error fed back."""
    sys_prompt = system + "\n\n" + schema_instructions(schema)
    convo = list(messages)
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        result: GenerationResult = await generate_fn(
            system=sys_prompt, messages=convo, temperature=temperature, max_tokens=4096
        )
        try:
            data = extract_json_object(result.text)
            return schema.model_validate(data)
        except (ProviderError, ValidationError) as exc:
            last_error = exc
            convo = convo + [
                {"role": "assistant", "content": result.text},
                {
                    "role": "user",
                    "content": (
                        f"That response was invalid: {exc}. "
                        "Return ONLY the corrected JSON object, nothing else."
                    ),
                },
            ]
    raise ProviderError(f"Structured generation failed after retries: {last_error}")
