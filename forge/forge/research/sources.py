"""Pluggable search-provider adapters. No provider is mandatory — whichever
env vars are set determines which adapters are active."""
from __future__ import annotations

import asyncio
import logging

import httpx

from ..config import Settings
from ..schemas import SourceResult

logger = logging.getLogger("forge.research.sources")


async def _searxng(settings: Settings, query: str, max_results: int) -> list[SourceResult]:
    if not settings.searxng_base_url:
        return []
    url = settings.searxng_base_url.rstrip("/") + "/search"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, params={"q": query, "format": "json"})
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("searxng query failed: %s", exc)
        return []
    out = []
    for item in data.get("results", [])[:max_results]:
        out.append(SourceResult(
            title=item.get("title", ""), url=item.get("url", ""), snippet=item.get("content", ""),
            provider="searxng", published_date=item.get("publishedDate", "") or "",
        ))
    return out


async def _brave(settings: Settings, query: str, max_results: int) -> list[SourceResult]:
    if not settings.brave_api_key:
        return []
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": max_results},
                headers={"X-Subscription-Token": settings.brave_api_key, "Accept": "application/json"},
            )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("brave query failed: %s", exc)
        return []
    out = []
    for item in (data.get("web", {}) or {}).get("results", [])[:max_results]:
        out.append(SourceResult(
            title=item.get("title", ""), url=item.get("url", ""), snippet=item.get("description", ""),
            provider="brave", published_date=item.get("age", "") or "",
        ))
    return out


async def _tavily(settings: Settings, query: str, max_results: int) -> list[SourceResult]:
    if not settings.tavily_api_key:
        return []
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://api.tavily.com/search",
                json={"api_key": settings.tavily_api_key, "query": query, "max_results": max_results},
            )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("tavily query failed: %s", exc)
        return []
    out = []
    for item in data.get("results", [])[:max_results]:
        out.append(SourceResult(
            title=item.get("title", ""), url=item.get("url", ""), snippet=item.get("content", ""),
            provider="tavily",
        ))
    return out


async def _exa(settings: Settings, query: str, max_results: int) -> list[SourceResult]:
    if not settings.exa_api_key:
        return []
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                "https://api.exa.ai/search",
                json={"query": query, "numResults": max_results, "contents": {"text": True}},
                headers={"x-api-key": settings.exa_api_key},
            )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("exa query failed: %s", exc)
        return []
    out = []
    for item in data.get("results", [])[:max_results]:
        text = (item.get("text") or "")[:500]
        out.append(SourceResult(
            title=item.get("title", ""), url=item.get("url", ""), snippet=text,
            provider="exa", published_date=item.get("publishedDate", "") or "",
        ))
    return out


_ADAPTERS = {"searxng": _searxng, "brave": _brave, "tavily": _tavily, "exa": _exa}


def configured_providers(settings: Settings) -> list[str]:
    active = []
    if settings.searxng_base_url:
        active.append("searxng")
    if settings.brave_api_key:
        active.append("brave")
    if settings.tavily_api_key:
        active.append("tavily")
    if settings.exa_api_key:
        active.append("exa")
    return active


async def search_all(settings: Settings, query: str, *, max_results: int = 5) -> list[SourceResult]:
    """Fan out to every configured provider concurrently, merge results."""
    providers = configured_providers(settings)
    if not providers:
        return []
    tasks = [_ADAPTERS[p](settings, query, max_results) for p in providers]
    results_lists = await asyncio.gather(*tasks, return_exceptions=False)
    merged: list[SourceResult] = []
    seen_urls: set[str] = set()
    for results in results_lists:
        for r in results:
            if r.url and r.url in seen_urls:
                continue
            seen_urls.add(r.url)
            merged.append(r)
    return merged
