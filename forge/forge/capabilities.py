"""Startup capability detection — FORGE must know what it can actually do
before it designs a strategy."""
from __future__ import annotations

import os
import platform
import shutil
import sys

import httpx

from .config import Settings
from .research.sources import configured_providers
from .schemas import CapabilityCheck, CapabilityRegistry, CapabilityStatus


def _tool_check(name: str, binary: str) -> CapabilityCheck:
    path = shutil.which(binary)
    if path:
        return CapabilityCheck(name=name, status=CapabilityStatus.READY, detail=path)
    return CapabilityCheck(name=name, status=CapabilityStatus.OPTIONAL, detail=f"{binary!r} not found on PATH")


async def _ollama_check(settings: Settings) -> CapabilityCheck:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
        if resp.status_code == 200:
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            detail = f"{len(models)} model(s): {', '.join(models[:5])}" if models else "reachable, no models pulled"
            return CapabilityCheck(name="ollama", status=CapabilityStatus.READY, detail=detail)
        return CapabilityCheck(name="ollama", status=CapabilityStatus.ERROR, detail=f"HTTP {resp.status_code}")
    except Exception as exc:  # noqa: BLE001
        return CapabilityCheck(name="ollama", status=CapabilityStatus.MISSING, detail=f"unreachable at {settings.ollama_base_url}: {exc}")


async def _internet_check() -> CapabilityCheck:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.head("https://1.1.1.1", follow_redirects=True)
        if resp.status_code < 500:
            return CapabilityCheck(name="internet", status=CapabilityStatus.READY, detail="reachable")
    except Exception as exc:  # noqa: BLE001
        return CapabilityCheck(name="internet", status=CapabilityStatus.MISSING, detail=str(exc))
    return CapabilityCheck(name="internet", status=CapabilityStatus.ERROR, detail="unexpected response")


def _filesystem_check(workspace_dir: str) -> CapabilityCheck:
    import tempfile
    try:
        with tempfile.NamedTemporaryFile(dir=workspace_dir, delete=True):
            pass
        return CapabilityCheck(name="filesystem_write", status=CapabilityStatus.READY, detail=workspace_dir)
    except Exception as exc:  # noqa: BLE001
        return CapabilityCheck(name="filesystem_write", status=CapabilityStatus.ERROR, detail=str(exc))


def _api_key_checks(settings: Settings) -> list[CapabilityCheck]:
    checks = []
    for name, val in [
        ("anthropic_api_key", settings.anthropic_api_key),
        ("openrouter_api_key", settings.openrouter_api_key),
        ("openai_compatible_api_key", settings.openai_compatible_api_key),
    ]:
        checks.append(CapabilityCheck(
            name=name,
            status=CapabilityStatus.READY if val else CapabilityStatus.OPTIONAL,
            detail="configured" if val else "not set (optional remote provider)",
        ))
    return checks


def _search_provider_checks(settings: Settings) -> CapabilityCheck:
    active = configured_providers(settings)
    if active:
        return CapabilityCheck(name="research_providers", status=CapabilityStatus.READY, detail=", ".join(active))
    return CapabilityCheck(
        name="research_providers", status=CapabilityStatus.OPTIONAL,
        detail="none configured (SEARXNG_BASE_URL / BRAVE_SEARCH_API_KEY / TAVILY_API_KEY / EXA_API_KEY)",
    )


async def detect_capabilities(settings: Settings) -> CapabilityRegistry:
    checks: list[CapabilityCheck] = [
        CapabilityCheck(name="os", status=CapabilityStatus.READY, detail=f"{platform.system()} {platform.release()}"),
        CapabilityCheck(
            name="shell", status=CapabilityStatus.READY,
            detail=os.environ.get("SHELL", "powershell" if platform.system() == "Windows" else "/bin/sh"),
        ),
        CapabilityCheck(name="python", status=CapabilityStatus.READY, detail=sys.version.split()[0]),
        _tool_check("git", "git"),
        _tool_check("node", "node"),
        _tool_check("docker", "docker"),
        _filesystem_check(settings.workspace_dir),
        await _ollama_check(settings),
        await _internet_check(),
        _search_provider_checks(settings),
        *_api_key_checks(settings),
    ]
    return CapabilityRegistry(checks=checks)
