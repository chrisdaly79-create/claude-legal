"""Web tools: fetch a URL, or run a search via whichever research provider is configured."""
from __future__ import annotations

import httpx

from ..schemas import ActionClass
from .base import Tool, ToolResult

_MAX_BODY_CHARS = 20_000


class WebFetchTool(Tool):
    name = "web_fetch"
    description = "Fetch a URL over HTTP(S) and return its text content (truncated if large)."
    input_schema = {
        "type": "object",
        "properties": {"url": {"type": "string"}, "timeout_s": {"type": "number"}},
        "required": ["url"],
    }
    default_action_class = ActionClass.READ_ONLY
    timeout_s = 20.0

    async def run(self, url: str, timeout_s: float | None = None) -> ToolResult:
        if not (url.startswith("http://") or url.startswith("https://")):
            return ToolResult(ok=False, error="url must start with http:// or https://")
        try:
            async with httpx.AsyncClient(timeout=timeout_s or self.timeout_s, follow_redirects=True) as client:
                resp = await client.get(url, headers={"User-Agent": "forge-agent/0.1"})
        except httpx.HTTPError as exc:
            return ToolResult(ok=False, error=f"fetch failed: {exc}")
        text = resp.text[:_MAX_BODY_CHARS]
        return ToolResult(
            ok=resp.status_code < 400,
            output={"status": resp.status_code, "url": str(resp.url), "text": text, "truncated": len(resp.text) > _MAX_BODY_CHARS},
            error="" if resp.status_code < 400 else f"HTTP {resp.status_code}",
        )


class SearchTool(Tool):
    name = "search"
    description = "Search the web via the configured research provider (SearXNG/Brave/Tavily/Exa) and return ranked results."
    input_schema = {
        "type": "object",
        "properties": {"query": {"type": "string"}, "max_results": {"type": "integer"}},
        "required": ["query"],
    }
    default_action_class = ActionClass.READ_ONLY
    timeout_s = 20.0

    def __init__(self, settings=None):
        self._settings = settings

    async def run(self, query: str, max_results: int = 5) -> ToolResult:
        from ..config import get_settings
        from ..research.sources import search_all

        settings = self._settings or get_settings()
        results = await search_all(settings, query, max_results=max_results)
        if not results:
            return ToolResult(ok=False, error="no research provider configured (set SEARXNG_BASE_URL / BRAVE_SEARCH_API_KEY / TAVILY_API_KEY / EXA_API_KEY)")
        return ToolResult(ok=True, output=[r.model_dump() for r in results])
