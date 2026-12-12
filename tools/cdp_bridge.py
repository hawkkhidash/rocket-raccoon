"""Lightweight Chrome DevTools Protocol (CDP) bridge for reliable tab registry, DOM search, link clicking, and smooth scrolling."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

try:
    from websockets.sync.client import connect as ws_connect
except Exception:  # pragma: no cover
    ws_connect = None  # type: ignore[assignment]


class CDPBridge:
    """Fast localhost CDP client with endpoint caching and atomic DOM automation helpers."""

    DEFAULT_PORTS = (9222, 9223, 9224, 9229)

    def __init__(self, ports: tuple[int, ...] = DEFAULT_PORTS) -> None:
        self.ports = ports
        self._active_port: int | None = None
        self._last_probe_at: float = 0.0
        self._probe_cooldown_s: float = 1.5
        self._msg_seq: int = 1

    # --- Endpoint & Tab Registry Discovery ----------------------------------------

    def discover_port(self, force: bool = False) -> int | None:
        """Find a responsive Chrome/Edge CDP debugging port (<150ms per probe)."""
        now = time.monotonic()
        if not force and self._active_port is None and (now - self._last_probe_at) < self._probe_cooldown_s:
            return None

        if self._active_port is not None:
            if self._ping_port(self._active_port):
                return self._active_port
            self._active_port = None

        self._last_probe_at = now
        for port in self.ports:
            if self._ping_port(port):
                self._active_port = port
                return port
        return None

    @staticmethod
    def _ping_port(port: int) -> bool:
        try:
            with httpx.Client(timeout=0.18) as client:
                r = client.get(f"http://127.0.0.1:{port}/json/version")
                return r.status_code == 200
        except Exception:
            return False

    def is_available(self, force: bool = False) -> bool:
        return self.discover_port(force=force) is not None

    def get_tab_registry(self, force: bool = False) -> list[dict[str, Any]]:
        """Return synchronized list of open CDP page tabs: tab_id, title, url, window_id, active."""
        port = self.discover_port(force=force)
        if port is None:
            return []
        try:
            with httpx.Client(timeout=0.35) as client:
                r = client.get(f"http://127.0.0.1:{port}/json/list")
                r.raise_for_status()
                raw_targets = r.json()
        except Exception:
            self._active_port = None
            return []

        pages = [t for t in raw_targets if t.get("type") == "page" and t.get("id")]
        tabs: list[dict[str, Any]] = []
        browser_ws = ""
        try:
            with httpx.Client(timeout=0.25) as client:
                ver = client.get(f"http://127.0.0.1:{port}/json/version").json()
                browser_ws = ver.get("webSocketDebuggerUrl", "")
        except Exception:
            browser_ws = ""

        # Optionally map each target to its real Chrome windowId via single browser socket
        win_map: dict[str, int] = {}
        if browser_ws and ws_connect is not None and pages:
            try:
                with ws_connect(browser_ws, open_timeout=0.4, close_timeout=0.2) as sock:
                    for idx, t in enumerate(pages, start=1):
                        tid = t["id"]
                        sock.send(json.dumps({"id": idx, "method": "Browser.getWindowForTarget", "params": {"targetId": tid}}))
                    for _ in pages:
                        raw = sock.recv(timeout=0.25)
                        msg = json.loads(raw)
                        rid = msg.get("id")
                        if isinstance(rid, int) and 1 <= rid <= len(pages):
                            res = msg.get("result") or {}
                            if "windowId" in res:
                                win_map[pages[rid - 1]["id"]] = int(res["windowId"])
            except Exception:
                pass

        for idx, t in enumerate(pages):
            tid = str(t["id"])
            tabs.append(
                {
                    "tab_id": tid,
                    "index": idx + 1,
                    "title": str(t.get("title") or "Untitled Tab"),
                    "url": str(t.get("url") or ""),
                    "window_id": win_map.get(tid, 1),
                    "active": idx == 0,  # /json/list places MRU/active tab first per CDP convention
                    "ws_url": str(t.get("webSocketDebuggerUrl") or ""),
                    "source": "cdp",
                }
            )
        return tabs

    def _call_ws(self, ws_url: str, method: str, params: dict[str, Any] | None = None, timeout: float = 1.8) -> dict[str, Any]:
        """Execute a single atomic CDP command cleanly on a WebSocket endpoint."""
        if ws_connect is None or not ws_url:
            raise RuntimeError("WebSocket CDP client unavailable.")
        seq = self._msg_seq
        self._msg_seq += 1
        with ws_connect(ws_url, open_timeout=0.6, close_timeout=0.3) as sock:
            sock.send(json.dumps({"id": seq, "method": method, "params": params or {}}))
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                rem = max(0.05, deadline - time.monotonic())
                raw = sock.recv(timeout=rem)
                data = json.loads(raw)
                if data.get("id") == seq:
                    if "error" in data:
                        raise RuntimeError(str(data["error"].get("message", data["error"])))
                    return data.get("result") or {}
        raise TimeoutError(f"CDP call '{method}' timed out.")

    def _eval_js(self, ws_url: str, expression: str, timeout: float = 2.0) -> Any:
        res = self._call_ws(
            ws_url,
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
            },
            timeout=timeout,
        )
        if res.get("exceptionDetails"):
            raise RuntimeError(str(res["exceptionDetails"].get("text", "JS evaluation error")))
        val = (res.get("result") or {}).get("value")
        return val

    # --- Tab Lifecycle Operations -------------------------------------------------

    def activate_tab(self, tab_id: str) -> bool:
        tabs = self.get_tab_registry()
        target = next((t for t in tabs if t["tab_id"] == tab_id), None)
        if not target or not target.get("ws_url"):
            port = self.discover_port()
            if port is None:
                return False
            try:
                with httpx.Client(timeout=0.4) as client:
                    r = client.get(f"http://127.0.0.1:{port}/json/activate/{tab_id}")
                    return r.status_code == 200
            except Exception:
                return False
        self._call_ws(target["ws_url"], "Target.activateTarget", {"targetId": tab_id})
        return True

    def create_tab(self, url: str = "chrome://newtab/") -> dict[str, Any]:
        port = self.discover_port()
        if port is None:
            return {"ok": False, "error": "CDP unavailable."}
        try:
            with httpx.Client(timeout=0.8) as client:
                r = client.put(f"http://127.0.0.1:{port}/json/new?{url}")
                if r.status_code != 200:
                    r = client.get(f"http://127.0.0.1:{port}/json/new?{url}")
                r.raise_for_status()
                info = r.json()
                return {
                    "ok": True,
                    "tab_id": info.get("id", ""),
                    "url": info.get("url", url),
                    "title": info.get("title", "New Tab"),
                }
        except Exception as exc:
            return {"ok": False, "error": f"CDP create tab failed: {exc}"}

    def check_unsaved_work(self, ws_url: str) -> bool:
        """Detect unsaved form edits or beforeunload handlers cleanly in the tab DOM."""
        if not ws_url or ws_connect is None:
            return False
        js = """(() => {
            if (typeof window.onbeforeunload === 'function') return true;
            const fields = document.querySelectorAll('textarea, input[type="text"], input[type="email"], [contenteditable="true"]');
            for (const el of fields) {
                if (el.closest('[role="search"]') || (el.type || '').toLowerCase() === 'search') continue;
                if (el.isContentEditable && (el.innerText || '').trim().length > 20) return true;
                if (typeof el.value === 'string' && typeof el.defaultValue === 'string' && el.value !== el.defaultValue && el.value.trim().length > 0) return true;
            }
            return false;
        })()"""
        try:
            return bool(self._eval_js(ws_url, js, timeout=0.6))
        except Exception:
            return False

    def close_tab(self, tab_id: str, tabs_snapshot: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Close ONLY tab_id via CDP, keeping Chrome alive if it was the last tab in its window."""
        port = self.discover_port()
        if port is None:
            return {"ok": False, "error": "CDP unavailable."}
        tabs = tabs_snapshot if tabs_snapshot is not None else self.get_tab_registry()
        target = next((t for t in tabs if t["tab_id"] == tab_id), None)
        if not target:
            return {"ok": False, "error": f"Tab '{tab_id}' no longer exists."}

        same_win = [t for t in tabs if t["window_id"] == target["window_id"]]
        if len(same_win) <= 1:
            self.create_tab("chrome://newtab/")
            time.sleep(0.08)

        try:
            with httpx.Client(timeout=0.8) as client:
                r = client.get(f"http://127.0.0.1:{port}/json/close/{tab_id}")
                if r.status_code != 200 and target.get("ws_url"):
                    self._call_ws(target["ws_url"], "Target.closeTarget", {"targetId": tab_id})
        except Exception as exc:
            return {"ok": False, "error": f"Failed closing tab '{target['title']}': {exc}"}

        # Verify target actually disappeared while Chrome remains responsive
        time.sleep(0.06)
        after_tabs = self.get_tab_registry()
        disappeared = not any(t["tab_id"] == tab_id for t in after_tabs)
        return {
            "ok": disappeared,
            "tab_id": tab_id,
            "closed_tab": target["title"],
            "verified_removed": disappeared,
            "remaining_tabs": len(after_tabs),
            "browser_kept_open": len(after_tabs) > 0,
        }

    # --- Navigation & Page Controls -----------------------------------------------

    def reload_tab(self, ws_url: str) -> bool:
        self._call_ws(ws_url, "Page.reload", {"ignoreCache": False})
        return True

    def navigate_history(self, ws_url: str, delta: int) -> dict[str, Any]:
        res = self._call_ws(ws_url, "Page.getNavigationHistory")
        entries = res.get("entries") or []
        idx = int(res.get("currentIndex", 0))
        nxt = idx + delta
        if nxt < 0 or nxt >= len(entries):
            direction = "back" if delta < 0 else "forward"
            return {"ok": False, "error": f"No {direction} page in this tab's history."}
        entry_id = entries[nxt]["id"]
        self._call_ws(ws_url, "Page.navigateToHistoryEntry", {"entryId": entry_id})
        return {"ok": True, "url": entries[nxt].get("url", ""), "title": entries[nxt].get("title", "")}

    # --- Intelligent Container-Aware Smooth Scroll ----------------------------------

    def scroll_page(self, ws_url: str, mode: str) -> dict[str, Any]:
        """Smooth-scroll main document OR active scrollable container when main body doesn't scroll."""
        js = f"""(() => {{
            const mode = {json.dumps(mode)};
            const isScrollable = (el) => {{
                if (!el) return false;
                const st = getComputedStyle(el);
                const ov = (st.overflowY || '') + ' ' + (st.overflow || '');
                if (!/(auto|scroll|overlay)/.test(ov) && el !== document.scrollingElement) return false;
                return (el.scrollHeight - el.clientHeight) > 24;
            }};
            let scroller = document.scrollingElement || document.documentElement;
            if (!isScrollable(scroller)) {{
                let best = null;
                let bestArea = 0;
                const all = document.querySelectorAll('main, section, div, article, [role="main"]');
                for (const el of all) {{
                    if (isScrollable(el)) {{
                        const r = el.getBoundingClientRect();
                        const area = r.width * r.height;
                        if (area > bestArea && r.width > 180 && r.height > 180) {{
                            bestArea = area;
                            best = el;
                        }}
                    }}
                }}
                if (best) scroller = best;
            }}
            const maxScroll = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
            const vh = scroller.clientHeight || window.innerHeight || 720;
            let top = scroller.scrollTop;
            if (mode === 'bottom') top = maxScroll;
            else if (mode === 'top') top = 0;
            else if (mode === 'half') top = Math.round(maxScroll * 0.5);
            else if (mode === 'little_down') top = Math.min(maxScroll, top + Math.round(vh * 0.30));
            else if (mode === 'little_up') top = Math.max(0, top - Math.round(vh * 0.30));
            else if (mode === 'slow_down') top = Math.min(maxScroll, top + Math.round(vh * 0.45));
            else if (mode === 'slow_up') top = Math.max(0, top - Math.round(vh * 0.45));
            else if (mode === 'step_down') top = Math.min(maxScroll, top + 140);
            else if (mode === 'step_up') top = Math.max(0, top - 140);
            else if (mode === 'up') top = Math.max(0, top - Math.round(vh * 0.72));
            else top = Math.min(maxScroll, top + Math.round(vh * 0.72));
            scroller.scrollTo({{ top, behavior: 'smooth' }});
            return {{
                ok: true,
                targetTop: top,
                maxScroll,
                scrollable: maxScroll > 0,
                containerTag: scroller.tagName || 'DOCUMENT'
            }};
        }})()"""
        return dict(self._eval_js(ws_url, js) or {"ok": True})

    # --- Intelligent DOM In-Site Search -------------------------------------------

    def search_in_active_site(self, ws_url: str, query: str) -> dict[str, Any]:
        """Locate the active website's native search field via DOM/ARIA and submit query in the SAME tab."""
        js = f"""(() => {{
            const query = {json.dumps(query)};
            const host = (location.hostname || '').toLowerCase();
            const isVisible = (el) => {{
                if (!el) return false;
                const r = el.getBoundingClientRect();
                const st = getComputedStyle(el);
                return r.width > 40 && r.height > 14 && st.visibility !== 'hidden' && st.display !== 'none';
            }};
            const siteSelectors = [];
            if (host.includes('youtube.com')) {{
                siteSelectors.push('input[name="search_query"]', 'yt-searchbox input', '#search-input input', 'input#search');
            }} else if (host.includes('google.')) {{
                siteSelectors.push('textarea[name="q"]', 'input[name="q"]');
            }} else if (host.includes('amazon.')) {{
                siteSelectors.push('#twotabsearchtextbox', 'input[name="field-keywords"]');
            }} else if (host.includes('wikipedia.org')) {{
                siteSelectors.push('#searchInput', 'input[name="search"]');
            }}
            siteSelectors.push(
                'input[type="search"]',
                '[role="searchbox"]',
                'input[aria-label*="search" i]',
                'input[placeholder*="search" i]',
                'textarea[aria-label*="search" i]',
                'textarea[placeholder*="search" i]',
                'input[name="q"]',
                'input[name="query"]',
                'input[name="s"]'
            );
            let box = null;
            for (const sel of siteSelectors) {{
                const candidates = document.querySelectorAll(sel);
                for (const c of candidates) {{
                    if (isVisible(c)) {{ box = c; break; }}
                }}
                if (box) break;
            }}
            if (!box) {{
                return {{ ok: false, no_search_field: true, host, url: location.href }};
            }}
            box.focus();
            const proto = box.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (setter) setter.call(box, query);
            else box.value = query;
            box.dispatchEvent(new Event('input', {{ bubbles: true }}));
            box.dispatchEvent(new Event('change', {{ bubbles: true }}));

            const form = box.closest('form');
            const submitBtn = form ? form.querySelector('button[type="submit"], input[type="submit"], #search-icon-legacy') : null;
            if (form) {{
                if (typeof form.requestSubmit === 'function') {{
                    try {{ form.requestSubmit(submitBtn || undefined); }}
                    catch (_) {{ form.submit(); }}
                }} else {{
                    form.submit();
                }}
            }} else if (submitBtn) {{
                submitBtn.click();
            }} else {{
                box.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }}));
                box.dispatchEvent(new KeyboardEvent('keyup', {{ key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }}));
            }}
            return {{ ok: true, host, url: location.href, selector: box.name || box.id || box.tagName }};
        }})()"""
        return dict(self._eval_js(ws_url, js) or {"ok": False})

    # --- Smart Link / Button / Video Interaction ---------------------------------

    def click_or_open_link(
        self,
        ws_url: str,
        ordinal: int | None = None,
        query: str = "",
        kind: str = "any",
        new_tab: bool = False,
        selected_only: bool = False,
    ) -> dict[str, Any]:
        """Find primary visible links, videos, search results, or buttons in the DOM and open/click cleanly."""
        js = f"""(() => {{
            const ordinal = {json.dumps(ordinal)};
            const query = {json.dumps(query.strip().lower())};
            const kind = {json.dumps(kind)};
            const selectedOnly = {json.dumps(selected_only)};
            const isVis = (el) => {{
                if (!el) return false;
                const r = el.getBoundingClientRect();
                const st = getComputedStyle(el);
                return r.width > 12 && r.height > 10 && st.visibility !== 'hidden' && st.display !== 'none';
            }};
            if (selectedOnly) {{
                const act = document.activeElement;
                if (act && act !== document.body && isVis(act)) {{
                    return {{ action: 'hit', title: (act.innerText || act.getAttribute('aria-label') || 'Selected item').trim().slice(0, 100), href: act.href || '' , selectorMatch: true }};
                }}
            }}
            const host = (location.hostname || '').toLowerCase();
            let raw = [];
            if (kind === 'video' || host.includes('youtube.com')) {{
                raw = Array.from(document.querySelectorAll('ytd-video-renderer a#video-title, ytd-rich-item-renderer a#video-title-link, a#video-title, a[href*="/watch?v="]'));
            }}
            if (raw.length === 0 && host.includes('google.')) {{
                raw = Array.from(document.querySelectorAll('#search a:has(h3), #rso a:has(h3), div.g a[href^="http"]'));
            }}
            if (raw.length === 0) {{
                const sel = kind === 'button' ? 'button, [role="button"], input[type="submit"], a[download], a[class*="btn" i], a[class*="download" i]' : 'main a[href], article a[href], a[href], button, [role="link"], [role="button"]';
                raw = Array.from(document.querySelectorAll(sel));
            }}
            const seen = new Set();
            const items = [];
            for (const el of raw) {{
                if (!isVis(el)) continue;
                const r = el.getBoundingClientRect();
                const text = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || el.value || '').replace(/\\s+/g, ' ').trim();
                const href = el.href || '';
                if (!text && !href) continue;
                if (el.closest('nav, header') && !query && kind !== 'button') continue;
                if (href && (href.startsWith('javascript:') || href === location.href + '#')) continue;
                const sig = text.slice(0, 60) + '|' + href;
                if (seen.has(sig)) continue;
                seen.add(sig);
                items.push({{ el, text: text.slice(0, 120), href, top: r.top, left: r.left }});
            }}
            items.sort((a, b) => Math.abs(a.top - b.top) > 12 ? (a.top - b.top) : (a.left - b.left));

            if (ordinal !== null && ordinal >= 1) {{
                const idx = ordinal - 1;
                if (idx >= items.length) return {{ action: 'none', count: items.length }};
                const pick = items[idx];
                window.__rocketLastPicked = pick.el;
                return {{ action: 'ready', title: pick.text || pick.href, href: pick.href }};
            }}
            if (kind === 'video' && !query) {{
                if (items.length === 0) return {{ action: 'none', count: 0 }};
                const pick = items[0];
                window.__rocketLastPicked = pick.el;
                return {{ action: 'ready', title: pick.text || 'Video', href: pick.href }};
            }}
            if (query) {{
                const qWords = query.split(/\\s+/).filter(w => w.length >= 2);
                const scored = [];
                for (const it of items) {{
                    const hay = (it.text + ' ' + it.href).toLowerCase();
                    if (it.text.toLowerCase() === query) {{
                        scored.push({{ it, score: 200 }});
                    }} else if (hay.includes(query)) {{
                        scored.push({{ it, score: 100 }});
                    }} else if (qWords.length) {{
                        const hits = qWords.filter(w => hay.includes(w)).length;
                        if (hits > 0) scored.push({{ it, score: hits * 20 }});
                    }}
                }}
                scored.sort((a, b) => b.score - a.score);
                if (scored.length === 0) return {{ action: 'none', count: items.length }};
                const topScore = scored[0].score;
                const ties = scored.filter(s => s.score === topScore);
                if (ties.length > 1 && topScore < 200 && ties.length <= 5) {{
                    return {{
                        action: 'clarify',
                        candidates: ties.slice(0, 4).map(t => ({{ title: t.it.text || t.it.href, href: t.it.href }}))
                    }};
                }}
                const pick = scored[0].it;
                window.__rocketLastPicked = pick.el;
                return {{ action: 'ready', title: pick.text || pick.href, href: pick.href }};
            }}
            return {{ action: 'none', count: items.length }};
        }})()"""
        probe = dict(self._eval_js(ws_url, js) or {"action": "none"})
        action = probe.get("action")
        if action == "clarify":
            return {
                "ok": False,
                "needs_clarification": True,
                "candidates": probe.get("candidates", []),
                "error": "Multiple links matched your description. Which one did you want?",
            }
        if action not in ("ready", "hit"):
            return {"ok": False, "error": "Could not find a matching clickable link or button on this page."}

        href = str(probe.get("href") or "")
        title = str(probe.get("title") or href or "link")
        if new_tab and href.startswith(("http://", "https://")):
            created = self.create_tab(href)
            if created.get("ok"):
                return {"ok": True, "opened_in_new_tab": True, "title": title, "url": href}

        # Click the resolved element directly in DOM
        click_js = """(() => {
            const el = window.__rocketLastPicked || document.activeElement;
            if (!el) return false;
            el.scrollIntoView({ block: 'center', behavior: 'instant' });
            el.click();
            return true;
        })()"""
        clicked = bool(self._eval_js(ws_url, click_js))
        if not clicked:
            return {"ok": False, "error": f"Found '{title}' but failed to click it."}
        return {"ok": True, "title": title, "url": href, "clicked": True}
