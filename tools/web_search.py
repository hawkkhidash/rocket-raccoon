"""Lightweight web search using DuckDuckGo HTML and optional browser launch."""

from __future__ import annotations

import urllib.parse
import webbrowser
from typing import Any

import httpx
from bs4 import BeautifulSoup

from tools.permissions import PermissionGuard


class WebSearchTool:
    """Performs quick web searches and optionally opens search results in the browser."""

    def __init__(self, guard: PermissionGuard) -> None:
        self.guard = guard

    def search(self, query: str, max_results: int = 5, open_in_browser: bool = False) -> dict[str, Any]:
        q = (query or "").strip()
        if not q:
            return {"ok": False, "error": "Search query cannot be empty."}

        encoded = urllib.parse.quote_plus(q)
        browser_url = f"https://duckduckgo.com/?q={encoded}"

        if open_in_browser:
            webbrowser.open(browser_url)
            self.guard.audit("web_search_browser", q, "success")
            return {"ok": True, "query": q, "opened_url": browser_url, "results": []}

        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RocketRaccoonAssistant/1.0"
            }
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                resp = client.post(
                    "https://html.duckduckgo.com/html/",
                    data={"q": q},
                    headers=headers,
                )
                resp.raise_for_status()

            soup = BeautifulSoup(resp.text, "html.parser")
            results: list[dict[str, str]] = []
            for block in soup.select(".result"):
                title_el = block.select_one(".result__a")
                snippet_el = block.select_one(".result__snippet")
                if not title_el:
                    continue
                href = title_el.get("href", "")
                results.append(
                    {
                        "title": title_el.get_text(strip=True),
                        "url": str(href),
                        "snippet": snippet_el.get_text(" ", strip=True) if snippet_el else "",
                    }
                )
                if len(results) >= max_results:
                    break

            self.guard.audit("web_search", q, "success", f"{len(results)} results")
            return {
                "ok": True,
                "query": q,
                "results": results,
                "browser_url": browser_url,
            }
        except Exception as exc:
            self.guard.audit("web_search", q, "fallback_browser", str(exc))
            return {
                "ok": False,
                "error": f"Web search request failed ({exc}). You can open '{browser_url}' in your browser.",
                "browser_url": browser_url,
            }
