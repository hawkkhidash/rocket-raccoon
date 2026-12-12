"""Lightweight web search using Google browser launch and quick result lookup."""

from __future__ import annotations

import threading
import time
import urllib.parse
import webbrowser
from typing import Any

import httpx
from bs4 import BeautifulSoup

from tools.permissions import PermissionGuard


class WebSearchTool:
    """Performs quick Google searches and optionally opens Google results in the browser."""

    def __init__(self, guard: PermissionGuard) -> None:
        self.guard = guard
        self._last_browser_query: str = ""
        self._last_browser_time: float = 0.0
        self._cancel_event = threading.Event()

    def cancel_pending(self) -> None:
        """Abort any pending search operation immediately."""
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    def search(self, query: str, max_results: int = 5, open_in_browser: bool = False) -> dict[str, Any]:
        if self._cancel_event.is_set():
            self._cancel_event.clear()
            return {"ok": False, "cancelled": True, "error": "Search cancelled."}
        q = (query or "").strip()
        if not q:
            return {"ok": False, "error": "Search query cannot be empty."}

        encoded = urllib.parse.quote_plus(q)
        browser_url = f"https://www.google.com/search?q={encoded}"

        if open_in_browser:
            now = time.monotonic()
            norm_q = " ".join(q.lower().split())
            if norm_q == self._last_browser_query and (now - self._last_browser_time) < 4.0:
                return {"ok": True, "query": q, "opened_url": browser_url, "deduped": True, "results": []}
            self._last_browser_query = norm_q
            self._last_browser_time = now
            if self._cancel_event.is_set():
                return {"ok": False, "cancelled": True, "error": "Search cancelled."}
            webbrowser.open(browser_url)
            self.guard.audit("web_search_browser", q, "success", browser_url)
            return {"ok": True, "query": q, "opened_url": browser_url, "results": []}

        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
            }
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                resp = client.get(
                    "https://www.google.com/search",
                    params={"q": q, "hl": "en"},
                    headers=headers,
                )
                resp.raise_for_status()

            soup = BeautifulSoup(resp.text, "html.parser")
            results: list[dict[str, str]] = []
            for block in soup.select("div.g, div[data-sokoban-container]"):
                title_el = block.select_one("h3")
                link_el = block.select_one("a[href]")
                snippet_el = block.select_one("div.VwiC3b, span.aCOpRe")
                if not title_el or not link_el:
                    continue
                href = str(link_el.get("href", ""))
                if not href.startswith("http"):
                    continue
                results.append(
                    {
                        "title": title_el.get_text(strip=True),
                        "url": href,
                        "snippet": snippet_el.get_text(" ", strip=True) if snippet_el else "",
                    }
                )
                if len(results) >= max_results:
                    break

            self.guard.audit("web_search", q, "success", f"{len(results)} Google results")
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
                "error": f"Google search request failed ({exc}). You can open '{browser_url}' in your browser.",
                "browser_url": browser_url,
            }
