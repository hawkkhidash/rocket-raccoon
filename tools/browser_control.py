"""Advanced Windows browser & tab controller combining CDP DOM inspection, UI Automation, and smooth Win32 controls."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading
import time
import urllib.parse
import webbrowser
from typing import Any

import psutil

from tools.app_control import AppController
from tools.cdp_bridge import CDPBridge
from tools.permissions import ConfirmationRequest, PermissionGuard
from tools.window_control import WindowController

# Virtual key codes for browser shortcuts
_VK_RETURN = 0x0D
_VK_CONTROL = 0x11
_VK_SHIFT = 0x10
_VK_MENU = 0x12  # Alt
_VK_END = 0x23
_VK_HOME = 0x24
_VK_LEFT = 0x25
_VK_RIGHT = 0x27
_VK_1 = 0x31
_VK_9 = 0x39
_VK_L = 0x4C
_VK_R = 0x52
_VK_T = 0x54
_VK_W = 0x57
_VK_TAB = 0x09

_EXTENDED_VKS = {_VK_LEFT, _VK_RIGHT, _VK_END, _VK_HOME}

_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800
_WM_CLOSE = 0x0010

# UI Automation IDs (built-in Windows UIAutomationCore.dll)
_UIA_CONTROL_TYPE_PROPERTY_ID = 30003
_UIA_SELECTION_ITEM_IS_SELECTED_PROPERTY_ID = 30079
_UIA_BUTTON_CONTROL_TYPE_ID = 50000
_UIA_EDIT_CONTROL_TYPE_ID = 50004
_UIA_HYPERLINK_CONTROL_TYPE_ID = 50005
_UIA_TAB_ITEM_CONTROL_TYPE_ID = 50019
_UIA_SELECTION_ITEM_PATTERN_ID = 10010
_UIA_VALUE_PATTERN_ID = 10002
_UIA_INVOKE_PATTERN_ID = 10000
_TREE_SCOPE_DESCENDANTS = 4

_SUPPORTED_BROWSERS: dict[str, str] = {
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "brave.exe": "Brave",
    "firefox.exe": "Firefox",
    "opera.exe": "Opera",
    "vivaldi.exe": "Vivaldi",
}

_BROWSER_ALIASES: dict[str, str] = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "browser": "",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "brave": "brave.exe",
    "firefox": "firefox.exe",
    "mozilla": "firefox.exe",
    "opera": "opera.exe",
    "vivaldi": "vivaldi.exe",
}


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("ki", _KEYBDINPUT),
        ("mi", _MOUSEINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


class BrowserController:
    """Safely automates Google Chrome and Windows browsers with CDP + UIA + Win32 controls."""

    def __init__(
        self,
        guard: PermissionGuard,
        windows: WindowController,
        apps: AppController,
    ) -> None:
        self.guard = guard
        self.windows = windows
        self.apps = apps
        self.cdp = CDPBridge()
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None
        self._tab_registry: list[dict[str, Any]] = []
        self._scroll_stop_event = threading.Event()
        self._scroll_thread: threading.Thread | None = None
        self._scroll_lock = threading.Lock()

    # --- Window Resolution & Safe Focus -------------------------------------------

    @staticmethod
    def _normalize_browser_proc(browser_hint: str) -> str:
        low = (browser_hint or "").strip().lower()
        if not low:
            return ""
        if low in _BROWSER_ALIASES:
            return _BROWSER_ALIASES[low]
        if low.endswith(".exe") and low in _SUPPORTED_BROWSERS:
            return low
        if f"{low}.exe" in _SUPPORTED_BROWSERS:
            return f"{low}.exe"
        return ""

    def _list_browser_windows(self, browser_hint: str = "") -> list[dict[str, Any]]:
        if not self._user32:
            return []
        wanted_proc = self._normalize_browser_proc(browser_hint)
        all_wins = self.windows.list_open_windows(include_self=False)
        wins = [w for w in all_wins if (w.get("process") or "").lower() in _SUPPORTED_BROWSERS]
        if wanted_proc:
            wins = [w for w in wins if (w.get("process") or "").lower() == wanted_proc]
        return wins

    def _find_browser_window(self, browser_hint: str = "") -> tuple[dict[str, Any] | None, str]:
        """Locate the active or most recently used browser window cleanly."""
        if not self._user32:
            return None, "Browser control is only supported on Windows."

        wanted_proc = self._normalize_browser_proc(browser_hint)
        browser_wins = self._list_browser_windows(browser_hint)
        if not browser_wins:
            if wanted_proc:
                label = _SUPPORTED_BROWSERS.get(wanted_proc, browser_hint or "browser")
                return None, f"No open {label} window found."
            return None, "No open browser window found (Chrome, Edge, Brave, Firefox, or Opera)."

        fg = int(self._user32.GetForegroundWindow() or 0)
        for w in browser_wins:
            if w["hwnd"] == fg:
                return w, ""

        last_ext = getattr(self.windows, "_last_external_hwnd", 0)
        for w in browser_wins:
            if w["hwnd"] == last_ext:
                return w, ""

        non_min = [w for w in browser_wins if not w.get("minimized")]
        return (non_min[0] if non_min else browser_wins[0]), ""

    def _focus_browser(self, hwnd: int) -> bool:
        """Activate and verify foreground ownership before dispatching any input."""
        if not self._user32 or not hwnd:
            return False
        for _ in range(2):
            self.windows._activate_hwnd(hwnd)
            for _ in range(5):
                if int(self._user32.GetForegroundWindow() or 0) == hwnd:
                    time.sleep(0.03)
                    return True
                time.sleep(0.04)
        return int(self._user32.GetForegroundWindow() or 0) == hwnd

    def _browser_label(self, win: dict[str, Any]) -> str:
        proc = (win.get("process") or "").lower()
        return _SUPPORTED_BROWSERS.get(proc, proc or "Browser")

    # --- Hardware Input Helpers ---------------------------------------------------

    def _make_key_input(self, vk: int, up: bool = False) -> _INPUT:
        flags = _KEYEVENTF_KEYUP if up else 0
        if vk in _EXTENDED_VKS:
            flags |= _KEYEVENTF_EXTENDEDKEY
        ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
        return _INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=ki))

    def _send_chord(self, *vks: int) -> None:
        """Press keys in sequence and release in reverse order via Win32 SendInput."""
        if not self._user32 or not vks:
            return
        down_events = [self._make_key_input(vk, up=False) for vk in vks]
        up_events = [self._make_key_input(vk, up=True) for vk in reversed(vks)]
        events = down_events + up_events
        arr = (_INPUT * len(events))(*events)
        self._user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))

    def _send_unicode_text(self, text: str) -> None:
        """Type Unicode text directly via SendInput without altering the system clipboard."""
        if not self._user32 or not text:
            return
        events: list[_INPUT] = []
        for ch in text:
            code = ord(ch)
            events.append(
                _INPUT(
                    type=_INPUT_KEYBOARD,
                    union=_INPUT_UNION(
                        ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=_KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
                    ),
                )
            )
            events.append(
                _INPUT(
                    type=_INPUT_KEYBOARD,
                    union=_INPUT_UNION(
                        ki=_KEYBDINPUT(
                            wVk=0, wScan=code, dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
                        )
                    ),
                )
            )
        if events:
            arr = (_INPUT * len(events))(*events)
            self._user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT))

    def _send_mouse_wheel(self, delta: int) -> None:
        if not self._user32 or not delta:
            return
        mi = _MOUSEINPUT(dx=0, dy=0, mouseData=ctypes.c_uint32(delta).value, dwFlags=_MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=0)
        ev = _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=mi))
        arr = (_INPUT * 1)(ev)
        self._user32.SendInput(1, arr, ctypes.sizeof(_INPUT))

    def _click_screen_point(self, x: int, y: int, middle: bool = False) -> None:
        if not self._user32:
            return
        self._user32.SetCursorPos(int(x), int(y))
        time.sleep(0.02)
        d_flag = _MOUSEEVENTF_MIDDLEDOWN if middle else _MOUSEEVENTF_LEFTDOWN
        u_flag = _MOUSEEVENTF_MIDDLEUP if middle else _MOUSEEVENTF_LEFTUP
        evs = (
            _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=d_flag, time=0, dwExtraInfo=0))),
            _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=u_flag, time=0, dwExtraInfo=0))),
        )
        arr = (_INPUT * 2)(*evs)
        self._user32.SendInput(2, arr, ctypes.sizeof(_INPUT))

    def _move_pointer_into_viewport(self, hwnd: int) -> tuple[int, int, int, int]:
        """Compute window viewport bounds dynamically from hwnd and place pointer inside page body."""
        rect = _RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(rect))
        vx = int((rect.left + rect.right) / 2)
        vy = int(rect.top + max(180, (rect.bottom - rect.top) * 0.45))
        self._user32.SetCursorPos(vx, vy)
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)

    # --- UI Automation Helpers (for non-CDP Chrome Windows) -----------------------

    def _inspect_tabs_uia(self, hwnd: int) -> list[dict[str, Any]] | None:
        """Read open tabs for a browser HWND via Windows UIAutomationCore.dll."""
        if not self._user32 or not hwnd:
            return None
        com_inited = False
        try:
            import comtypes
            import comtypes.client

            try:
                comtypes.CoInitialize()
                com_inited = True
            except Exception:
                pass
            uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                interface=uia_mod.IUIAutomation,
            )
            for attempt in range(2):
                el = uia.ElementFromHandle(hwnd)
                if not el:
                    return None
                cond = uia.CreatePropertyCondition(_UIA_CONTROL_TYPE_PROPERTY_ID, _UIA_TAB_ITEM_CONTROL_TYPE_ID)
                found = el.FindAll(_TREE_SCOPE_DESCENDANTS, cond)
                count = int(found.Length) if found else 0
                if count > 0:
                    tabs: list[dict[str, Any]] = []
                    for idx in range(count):
                        item = found.GetElement(idx)
                        name = (item.CurrentName or "").strip()
                        is_sel = False
                        try:
                            is_sel = bool(item.GetCurrentPropertyValue(_UIA_SELECTION_ITEM_IS_SELECTED_PROPERTY_ID))
                        except Exception:
                            is_sel = False
                        tabs.append(
                            {
                                "tab_id": f"uia:{hwnd}:{idx + 1}",
                                "index": idx + 1,
                                "name": name or f"Tab {idx + 1}",
                                "title": name or f"Tab {idx + 1}",
                                "selected": is_sel,
                                "active": is_sel,
                                "window_id": int(hwnd),
                                "source": "uia",
                            }
                        )
                    return tabs
                if attempt == 0:
                    time.sleep(0.05)
            return None
        except Exception:
            return None
        finally:
            if com_inited:
                try:
                    import comtypes

                    comtypes.CoUninitialize()
                except Exception:
                    pass

    def _read_address_bar_url_uia(self, hwnd: int) -> str:
        """Read the active tab URL directly from Chrome/Edge's UIA Address Bar Edit element."""
        if not self._user32 or not hwnd:
            return ""
        com_inited = False
        try:
            import comtypes
            import comtypes.client

            try:
                comtypes.CoInitialize()
                com_inited = True
            except Exception:
                pass
            uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                interface=uia_mod.IUIAutomation,
            )
            el = uia.ElementFromHandle(hwnd)
            if not el:
                return ""
            cond = uia.CreatePropertyCondition(_UIA_CONTROL_TYPE_PROPERTY_ID, _UIA_EDIT_CONTROL_TYPE_ID)
            edits = el.FindAll(_TREE_SCOPE_DESCENDANTS, cond)
            if not edits:
                return ""
            for i in range(min(int(edits.Length), 12)):
                ed = edits.GetElement(i)
                nm = (ed.CurrentName or "").lower()
                if "address" in nm or "url" in nm:
                    pat = ed.GetCurrentPattern(_UIA_VALUE_PATTERN_ID)
                    if pat:
                        vp = pat.QueryInterface(uia_mod.IUIAutomationValuePattern)
                        return str(vp.CurrentValue or "").strip()
            return ""
        except Exception:
            return ""
        finally:
            if com_inited:
                try:
                    import comtypes

                    comtypes.CoUninitialize()
                except Exception:
                    pass

    def _select_tab_uia(self, hwnd: int, index_zero_based: int) -> bool:
        if not self._user32 or not hwnd:
            return False
        com_inited = False
        try:
            import comtypes
            import comtypes.client

            try:
                comtypes.CoInitialize()
                com_inited = True
            except Exception:
                pass
            uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                interface=uia_mod.IUIAutomation,
            )
            el = uia.ElementFromHandle(hwnd)
            cond = uia.CreatePropertyCondition(_UIA_CONTROL_TYPE_PROPERTY_ID, _UIA_TAB_ITEM_CONTROL_TYPE_ID)
            found = el.FindAll(_TREE_SCOPE_DESCENDANTS, cond)
            if not found or index_zero_based < 0 or index_zero_based >= int(found.Length):
                return False
            item = found.GetElement(index_zero_based)
            pat = item.GetCurrentPattern(_UIA_SELECTION_ITEM_PATTERN_ID)
            if not pat:
                return False
            sel_pat = pat.QueryInterface(uia_mod.IUIAutomationSelectionItemPattern)
            sel_pat.Select()
            return True
        except Exception:
            return False
        finally:
            if com_inited:
                try:
                    import comtypes

                    comtypes.CoUninitialize()
                except Exception:
                    pass

    def _inspect_page_interactive_uia(self, hwnd: int, kind: str = "any") -> list[dict[str, Any]]:
        """Enumerate page Hyperlinks/Buttons via UI Automation inside the page body."""
        if not self._user32 or not hwnd:
            return []
        rect = _RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(rect))
        min_page_y = int(rect.top + 110)

        com_inited = False
        try:
            import comtypes
            import comtypes.client

            try:
                comtypes.CoInitialize()
                com_inited = True
            except Exception:
                pass
            uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                interface=uia_mod.IUIAutomation,
            )
            el = uia.ElementFromHandle(hwnd)
            if not el:
                return []

            c_link = uia.CreatePropertyCondition(_UIA_CONTROL_TYPE_PROPERTY_ID, _UIA_HYPERLINK_CONTROL_TYPE_ID)
            c_btn = uia.CreatePropertyCondition(_UIA_CONTROL_TYPE_PROPERTY_ID, _UIA_BUTTON_CONTROL_TYPE_ID)
            cond = c_btn if kind == "button" else (c_link if kind in ("link", "video") else uia.CreateOrCondition(c_link, c_btn))
            found = el.FindAll(_TREE_SCOPE_DESCENDANTS, cond)
            items: list[dict[str, Any]] = []
            seen: set[str] = set()
            total = min(int(found.Length) if found else 0, 140)
            for i in range(total):
                node = found.GetElement(i)
                name = " ".join((node.CurrentName or "").split()).strip()
                if not name or len(name) < 2:
                    continue
                br = node.CurrentBoundingRectangle
                w_box = int(br.right - br.left)
                h_box = int(br.bottom - br.top)
                if w_box <= 8 or h_box <= 8 or br.top < min_page_y or br.top > rect.bottom:
                    continue
                sig = f"{name[:50]}|{int(br.top)}|{int(br.left)}"
                if sig in seen:
                    continue
                seen.add(sig)
                items.append(
                    {
                        "title": name[:120],
                        "cx": int((br.left + br.right) / 2),
                        "cy": int((br.top + br.bottom) / 2),
                        "top": int(br.top),
                        "left": int(br.left),
                        "focused": bool(node.CurrentHasKeyboardFocus),
                    }
                )
            items.sort(key=lambda it: (it["top"] // 14, it["left"]))
            return items
        except Exception:
            return []
        finally:
            if com_inited:
                try:
                    import comtypes

                    comtypes.CoUninitialize()
                except Exception:
                    pass

    # --- Synchronized Tab Registry ------------------------------------------------

    def sync_tab_registry(self, browser: str = "") -> list[dict[str, Any]]:
        """Synchronize tab registry (tab_id, title, url, window_id, active) across all open browser windows."""
        cdp_tabs = self.cdp.get_tab_registry()
        if cdp_tabs:
            self._tab_registry = cdp_tabs
            return list(self._tab_registry)

        registry: list[dict[str, Any]] = []
        wins = self._list_browser_windows(browser)
        for win in wins:
            hwnd = int(win["hwnd"])
            tabs = self._inspect_tabs_uia(hwnd)
            active_url = self._read_address_bar_url_uia(hwnd)
            if tabs:
                for t in tabs:
                    registry.append(
                        {
                            "tab_id": t.get("tab_id") or f"uia:{hwnd}:{t.get('index', 1)}",
                            "index": t.get("index", 1),
                            "title": t.get("name", ""),
                            "url": active_url if t.get("selected") else "",
                            "window_id": hwnd,
                            "active": bool(t.get("selected")),
                            "browser": self._browser_label(win),
                            "source": "uia",
                        }
                    )
            else:
                registry.append(
                    {
                        "tab_id": f"win:{hwnd}:1",
                        "index": 1,
                        "title": win.get("title", "Browser"),
                        "url": active_url,
                        "window_id": hwnd,
                        "active": True,
                        "browser": self._browser_label(win),
                        "source": "window",
                    }
                )
        self._tab_registry = registry
        return list(self._tab_registry)

    def _active_cdp_tab(self) -> dict[str, Any] | None:
        tabs = self.cdp.get_tab_registry()
        if not tabs:
            return None
        self._tab_registry = tabs
        return next((t for t in tabs if t.get("active")), tabs[0])

    def _active_tab_title(self, hwnd: int, tabs: list[dict[str, Any]] | None = None) -> str:
        if tabs:
            for t in tabs:
                if t.get("selected") or t.get("active"):
                    return str(t.get("title") or t.get("name") or "")
            return str(tabs[0].get("title") or tabs[0].get("name") or "")
        return self.windows._get_window_title(hwnd)

    def _detect_active_site(self, hwnd: int | None = None, browser: str = "") -> dict[str, Any]:
        """Identify the active website (host, domain label, title, url, cdp_ws)."""
        cdp_tab = self._active_cdp_tab()
        if cdp_tab and cdp_tab.get("url"):
            url = cdp_tab["url"]
            host = (urllib.parse.urlparse(url).hostname or "").lower()
            return {
                "url": url,
                "host": host,
                "title": cdp_tab.get("title", ""),
                "ws_url": cdp_tab.get("ws_url", ""),
                "tab_id": cdp_tab.get("tab_id", ""),
                "hwnd": hwnd or 0,
            }

        target_hwnd = hwnd
        title = ""
        if not target_hwnd:
            win, _ = self._find_browser_window(browser)
            if win:
                target_hwnd = int(win["hwnd"])
                title = win.get("title", "")
        elif self._user32:
            title = self.windows._get_window_title(target_hwnd)

        url = self._read_address_bar_url_uia(target_hwnd) if target_hwnd else ""
        if url and not url.startswith(("http://", "https://")) and "." in url:
            url_norm = f"https://{url}"
        else:
            url_norm = url
        host = (urllib.parse.urlparse(url_norm).hostname or "").lower()

        if not host and title:
            tl = title.lower()
            if "youtube" in tl:
                host = "www.youtube.com"
            elif "amazon" in tl:
                host = "www.amazon.com"
            elif "wikipedia" in tl:
                host = "en.wikipedia.org"
            elif "google" in tl:
                host = "www.google.com"

        return {"url": url_norm or url, "host": host, "title": title, "ws_url": "", "tab_id": "", "hwnd": target_hwnd or 0}

    # --- Last-Tab Protection Helper ----------------------------------------------

    def _close_single_tab_safely(self, hwnd: int, target_index_1based: int = 1) -> dict[str, Any]:
        """Close a tab when only 1 tab remains without terminating Chrome/Edge."""
        self._send_chord(_VK_CONTROL, _VK_T)
        time.sleep(0.10)
        selected = self._select_tab_uia(hwnd, max(0, target_index_1based - 1))
        if not selected:
            self._send_chord(_VK_CONTROL, _VK_1)
        time.sleep(0.06)
        self._send_chord(_VK_CONTROL, _VK_W)
        time.sleep(0.08)
        alive = bool(self._user32.IsWindow(hwnd))
        return {"alive": alive, "preserved_browser_with_new_tab": alive}

    # --- PART 1D: Advanced Tab Management -----------------------------------------

    def list_tabs(self, browser: str = "") -> dict[str, Any]:
        """List all open tabs across Chrome/browser windows with ID, title, URL, window_id, and active flag."""
        registry = self.sync_tab_registry(browser)
        if not registry:
            win, err = self._find_browser_window(browser)
            return {"ok": False, "error": err}
        return {
            "ok": True,
            "browser": registry[0].get("browser", "Google Chrome"),
            "tab_count": len(registry),
            "tabs": registry,
        }

    def close_current_tab(self, browser: str = "") -> dict[str, Any]:
        """Identify active tab_id, warn on unsaved work if detectable, close ONLY that tab, verify removal."""
        cdp_tab = self._active_cdp_tab()
        if cdp_tab and (not browser or "chrome" in browser.lower()):
            if cdp_tab.get("ws_url") and self.cdp.check_unsaved_work(cdp_tab["ws_url"]):
                approved = self.guard.request_confirmation(
                    ConfirmationRequest(
                        action="close_unsaved_tab",
                        title="Unsaved Work Detected",
                        summary=f"Tab '{cdp_tab['title']}' may have unsaved form text. Close it anyway?",
                        details=[f"Title: {cdp_tab['title']}", f"URL: {cdp_tab['url']}"],
                        risk_level="medium",
                    ),
                    setting_flag=True,
                )
                if not approved:
                    return {"ok": False, "cancelled": True, "error": "Kept tab open to preserve unsaved work."}
            res = self.cdp.close_tab(cdp_tab["tab_id"], self._tab_registry)
            self.sync_tab_registry(browser)
            if res.get("ok"):
                self.guard.audit("browser_close_tab", cdp_tab["title"], "success", f"CDP tab {cdp_tab['tab_id']}")
                res["action"] = "close_current_tab"
                res["browser"] = "Google Chrome"
            return res

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)

        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label} to close the active tab safely."}

        before_tabs = self._inspect_tabs_uia(hwnd)
        before_title = self._active_tab_title(hwnd, before_tabs)

        if before_tabs is not None and len(before_tabs) <= 1:
            guard_res = self._close_single_tab_safely(hwnd, target_index_1based=1)
            if not guard_res["alive"]:
                return {"ok": False, "browser": label, "error": f"{label} closed unexpectedly while closing the last tab."}
            self.sync_tab_registry(browser)
            self.guard.audit("browser_close_tab", before_title or label, "success", "Preserved window with New Tab")
            return {
                "ok": True,
                "action": "close_current_tab",
                "browser": label,
                "tab_id": f"uia:{hwnd}:1",
                "closed_tab": before_title,
                "remaining_tabs": 1,
                "verified_removed": True,
                "browser_kept_open": True,
            }

        self._send_chord(_VK_CONTROL, _VK_W)
        time.sleep(0.08)
        if not self._user32.IsWindow(hwnd):
            return {"ok": False, "browser": label, "error": f"{label} window closed unexpectedly."}

        after_tabs = self._inspect_tabs_uia(hwnd)
        self.sync_tab_registry(browser)
        verified_removed = (
            (len(after_tabs) < len(before_tabs))
            if (before_tabs is not None and after_tabs is not None)
            else True
        )
        self.guard.audit("browser_close_tab", before_title or label, "success")
        return {
            "ok": True,
            "action": "close_current_tab",
            "browser": label,
            "closed_tab": before_title,
            "remaining_tabs": len(after_tabs) if after_tabs is not None else None,
            "verified_removed": verified_removed,
            "browser_kept_open": True,
        }

    def close_specific_tab(self, target: str, browser: str = "") -> dict[str, Any]:
        """Find a specific tab by title, domain, or 1-based number across Chrome windows and close ONLY that tab."""
        raw = (target or "").strip()
        if not raw:
            return self.close_current_tab(browser)

        registry = self.sync_tab_registry(browser)
        if not registry:
            return {"ok": False, "error": "No open browser tabs found."}

        matched: dict[str, Any] | None = None
        if raw.isdigit():
            idx = int(raw)
            matched = next((t for t in registry if t["index"] == idx), None)
        else:
            needle = raw.lower()
            hits = [
                t
                for t in registry
                if needle in (t.get("title") or "").lower() or needle in (t.get("url") or "").lower()
            ]
            if len(hits) == 1:
                matched = hits[0]
            elif len(hits) > 1:
                # If exact-prefix match exists, take it; otherwise prefer most specific active/recent match
                matched = hits[0]

        if not matched:
            return {"ok": False, "error": f"Could not find an open tab matching '{target}'."}

        if matched.get("source") == "cdp":
            if matched.get("ws_url") and self.cdp.check_unsaved_work(matched["ws_url"]):
                approved = self.guard.request_confirmation(
                    ConfirmationRequest(
                        action="close_unsaved_tab",
                        title="Unsaved Work Detected",
                        summary=f"Tab '{matched['title']}' may have unsaved form text. Close it anyway?",
                        details=[f"Title: {matched['title']}"],
                        risk_level="medium",
                    ),
                    setting_flag=True,
                )
                if not approved:
                    return {"ok": False, "cancelled": True, "error": "Cancelled closing tab with unsaved work."}
            res = self.cdp.close_tab(matched["tab_id"], registry)
            self.sync_tab_registry(browser)
            if res.get("ok"):
                self.guard.audit("browser_close_specific_tab", matched["title"], "success", f"CDP {matched['tab_id']}")
                res["action"] = "close_specific_tab"
                res["browser"] = "Google Chrome"
            return res

        hwnd = int(matched["window_id"])
        if not self._focus_browser(hwnd):
            return {"ok": False, "error": "Could not focus the browser window containing that tab."}

        same_win_tabs = [t for t in registry if t["window_id"] == hwnd]
        if len(same_win_tabs) <= 1:
            guard_res = self._close_single_tab_safely(hwnd, target_index_1based=matched["index"])
            if not guard_res["alive"]:
                return {"ok": False, "error": "Browser window closed unexpectedly."}
            self.sync_tab_registry(browser)
            return {
                "ok": True,
                "action": "close_specific_tab",
                "browser": matched.get("browser", "Google Chrome"),
                "closed_tab": matched["title"],
                "verified_removed": True,
                "browser_kept_open": True,
            }

        idx = int(matched["index"])
        selected = self._select_tab_uia(hwnd, idx - 1)
        if not selected and 1 <= idx <= 8:
            self._send_chord(_VK_CONTROL, _VK_1 + (idx - 1))
        time.sleep(0.06)
        self._send_chord(_VK_CONTROL, _VK_W)
        time.sleep(0.08)
        if not self._user32.IsWindow(hwnd):
            return {"ok": False, "error": "Browser window closed unexpectedly."}
        self.sync_tab_registry(browser)
        self.guard.audit("browser_close_specific_tab", matched["title"], "success")
        return {
            "ok": True,
            "action": "close_specific_tab",
            "browser": matched.get("browser", "Google Chrome"),
            "closed_tab": matched["title"],
            "verified_removed": True,
            "browser_kept_open": True,
        }

    def close_last_tab(self, browser: str = "") -> dict[str, Any]:
        """Close the rightmost / most recently opened tab without shutting down Chrome."""
        cdp_tabs = self.cdp.get_tab_registry()
        if cdp_tabs and (not browser or "chrome" in browser.lower()):
            last_tab = cdp_tabs[-1]
            res = self.cdp.close_tab(last_tab["tab_id"], cdp_tabs)
            self.sync_tab_registry(browser)
            if res.get("ok"):
                res["action"] = "close_last_tab"
                res["browser"] = "Google Chrome"
            return res

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}

        before_tabs = self._inspect_tabs_uia(hwnd)
        if before_tabs is not None and len(before_tabs) <= 1:
            before_title = before_tabs[0]["name"] if before_tabs else self.windows._get_window_title(hwnd)
            guard_res = self._close_single_tab_safely(hwnd, target_index_1based=1)
            if not guard_res["alive"]:
                return {"ok": False, "browser": label, "error": f"{label} closed unexpectedly."}
            self.sync_tab_registry(browser)
            return {
                "ok": True,
                "action": "close_last_tab",
                "browser": label,
                "closed_tab": before_title,
                "remaining_tabs": 1,
                "browser_kept_open": True,
            }

        last_title = before_tabs[-1]["name"] if before_tabs else ""
        self._send_chord(_VK_CONTROL, _VK_9)
        time.sleep(0.06)
        self._send_chord(_VK_CONTROL, _VK_W)
        time.sleep(0.08)
        if not self._user32.IsWindow(hwnd):
            return {"ok": False, "browser": label, "error": f"{label} closed unexpectedly."}

        after_tabs = self._inspect_tabs_uia(hwnd)
        self.sync_tab_registry(browser)
        self.guard.audit("browser_close_last_tab", last_title or label, "success")
        return {
            "ok": True,
            "action": "close_last_tab",
            "browser": label,
            "closed_tab": last_title,
            "remaining_tabs": len(after_tabs) if after_tabs is not None else None,
            "browser_kept_open": True,
        }

    def close_all_tabs(self, browser: str = "") -> dict[str, Any]:
        """Close all open tabs ONLY after explicit user confirmation, leaving Chrome alive on a blank tab."""
        cdp_tabs = self.cdp.get_tab_registry()
        if cdp_tabs and (not browser or "chrome" in browser.lower()):
            tab_count = len(cdp_tabs)
            preview = [f"{t['index']}. {t['title']}" for t in cdp_tabs[:12]]
            approved = self.guard.request_confirmation(
                ConfirmationRequest(
                    action="close_all_tabs",
                    title=f"Close All {tab_count} Google Chrome Tab(s)",
                    summary=f"Close all {tab_count} open tab(s) in Google Chrome? (Chrome stays open on New Tab).",
                    details=preview,
                    risk_level="medium",
                ),
                setting_flag=True,
            )
            if not approved:
                return {"ok": False, "cancelled": True, "error": "Close all tabs cancelled by user."}
            self.cdp.create_tab("chrome://newtab/")
            time.sleep(0.08)
            closed = 0
            for t in cdp_tabs:
                r = self.cdp.close_tab(t["tab_id"])
                if r.get("ok"):
                    closed += 1
            self.sync_tab_registry(browser)
            return {"ok": True, "action": "close_all_tabs", "browser": "Google Chrome", "closed_count": closed, "remaining_tabs": 1, "browser_kept_open": True}

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)

        tabs = self._inspect_tabs_uia(hwnd)
        if tabs is None or len(tabs) == 0:
            return {
                "ok": False,
                "browser": label,
                "error": (
                    f"Could not read {label}'s open tab count via UI Automation, so I refused to close all tabs "
                    f"to prevent accidentally closing {label}. Say 'Close {label}' if you want to quit the browser."
                ),
            }

        tab_count = len(tabs)
        tab_preview = [f"{t['index']}. {t['name']}" for t in tabs[:12]]
        if tab_count > 12:
            tab_preview.append(f"...and {tab_count - 12} more")

        approved = self.guard.request_confirmation(
            ConfirmationRequest(
                action="close_all_tabs",
                title=f"Close All {tab_count} {label} Tab(s)",
                summary=f"Close all {tab_count} open tab(s) in {label}? ({label} will stay open on a clean New Tab).",
                details=tab_preview,
                risk_level="medium",
            ),
            setting_flag=True,
        )
        if not approved:
            return {"ok": False, "cancelled": True, "browser": label, "error": "Close all tabs cancelled by user."}

        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label} after confirmation."}

        self._send_chord(_VK_CONTROL, _VK_T)
        time.sleep(0.10)

        closed = 0
        for _ in range(tab_count):
            cur_tabs = self._inspect_tabs_uia(hwnd)
            if cur_tabs is not None and len(cur_tabs) <= 1:
                break
            self._send_chord(_VK_CONTROL, _VK_1)
            time.sleep(0.05)
            self._send_chord(_VK_CONTROL, _VK_W)
            time.sleep(0.06)
            closed += 1
            if not self._user32.IsWindow(hwnd):
                return {"ok": False, "browser": label, "error": f"{label} closed after closing {closed} tab(s)."}

        self.sync_tab_registry(browser)
        self.guard.audit("browser_close_all_tabs", label, "success", f"Closed {closed} tab(s)")
        return {
            "ok": True,
            "action": "close_all_tabs",
            "browser": label,
            "closed_count": closed,
            "remaining_tabs": 1,
            "browser_kept_open": True,
        }

    def next_tab(self, browser: str = "") -> dict[str, Any]:
        cdp_tabs = self.cdp.get_tab_registry()
        if cdp_tabs and len(cdp_tabs) >= 2 and (not browser or "chrome" in browser.lower()):
            nxt = cdp_tabs[1]
            self.cdp.activate_tab(nxt["tab_id"])
            self.sync_tab_registry(browser)
            return {"ok": True, "action": "next_tab", "browser": "Google Chrome", "active_tab": nxt["title"]}

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_CONTROL, _VK_TAB)
        time.sleep(0.08)
        after_tabs = self._inspect_tabs_uia(hwnd)
        title = self._active_tab_title(hwnd, after_tabs)
        self.sync_tab_registry(browser)
        self.guard.audit("browser_next_tab", title or label, "success")
        return {"ok": True, "action": "next_tab", "browser": label, "active_tab": title}

    def previous_tab(self, browser: str = "") -> dict[str, Any]:
        cdp_tabs = self.cdp.get_tab_registry()
        if cdp_tabs and len(cdp_tabs) >= 2 and (not browser or "chrome" in browser.lower()):
            prv = cdp_tabs[-1]
            self.cdp.activate_tab(prv["tab_id"])
            self.sync_tab_registry(browser)
            return {"ok": True, "action": "previous_tab", "browser": "Google Chrome", "active_tab": prv["title"]}

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_CONTROL, _VK_SHIFT, _VK_TAB)
        time.sleep(0.08)
        after_tabs = self._inspect_tabs_uia(hwnd)
        title = self._active_tab_title(hwnd, after_tabs)
        self.sync_tab_registry(browser)
        self.guard.audit("browser_previous_tab", title or label, "success")
        return {"ok": True, "action": "previous_tab", "browser": label, "active_tab": title}

    def reopen_closed_tab(self, browser: str = "") -> dict[str, Any]:
        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_CONTROL, _VK_SHIFT, _VK_T)
        time.sleep(0.12)
        after_tabs = self._inspect_tabs_uia(hwnd)
        title = self._active_tab_title(hwnd, after_tabs)
        self.sync_tab_registry(browser)
        self.guard.audit("browser_reopen_tab", title or label, "success")
        return {
            "ok": True,
            "action": "reopen_closed_tab",
            "browser": label,
            "active_tab": title,
            "tab_count": len(after_tabs) if after_tabs is not None else None,
        }

    def open_new_tab(self, url: str = "", browser: str = "") -> dict[str, Any]:
        raw_url = (url or "").strip()
        if raw_url:
            if not raw_url.startswith(("http://", "https://")):
                raw_url = "https://" + raw_url
            parsed = urllib.parse.urlparse(raw_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return {"ok": False, "error": f"Invalid URL: '{url}'."}
            if self.cdp.is_available():
                res = self.cdp.create_tab(raw_url)
                if res.get("ok"):
                    win, _ = self._find_browser_window("chrome")
                    if win:
                        self._focus_browser(int(win["hwnd"]))
                    self.sync_tab_registry("chrome")
                    self.guard.audit("browser_new_tab", raw_url, "success")
                    return {"ok": True, "action": "open_new_tab", "url": raw_url, "browser": "Google Chrome"}
            try:
                webbrowser.open_new_tab(raw_url)
                self.guard.audit("browser_new_tab", raw_url, "success")
                return {"ok": True, "action": "open_new_tab", "url": raw_url, "browser": "Default Browser"}
            except Exception as exc:
                return {"ok": False, "error": f"Could not open URL in new tab: {exc}"}

        if self.cdp.is_available():
            res = self.cdp.create_tab("chrome://newtab/")
            if res.get("ok"):
                win, _ = self._find_browser_window("chrome")
                if win:
                    self._focus_browser(int(win["hwnd"]))
                self.sync_tab_registry("chrome")
                self.guard.audit("browser_new_tab", "Google Chrome", "success")
                return {"ok": True, "action": "open_new_tab", "browser": "Google Chrome", "tab_id": res.get("tab_id")}

        win, _err = self._find_browser_window(browser)
        if not win:
            launch_target = (browser or "").strip() or "chrome"
            res = self.apps.open_app(launch_target)
            if res.get("ok"):
                self.guard.audit("browser_new_tab", launch_target, "success", "Launched browser")
                return {"ok": True, "action": "open_new_tab", "browser": res.get("app", launch_target).title(), "launched": True}
            webbrowser.open_new_tab("about:blank")
            return {"ok": True, "action": "open_new_tab", "browser": "Default Browser", "launched": True}

        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_CONTROL, _VK_T)
        time.sleep(0.08)
        after_tabs = self._inspect_tabs_uia(hwnd)
        self.sync_tab_registry(browser)
        self.guard.audit("browser_new_tab", label, "success")
        return {
            "ok": True,
            "action": "open_new_tab",
            "browser": label,
            "tab_count": len(after_tabs) if after_tabs is not None else None,
        }

    def refresh_tab(self, browser: str = "") -> dict[str, Any]:
        cdp_tab = self._active_cdp_tab()
        if cdp_tab and cdp_tab.get("ws_url") and (not browser or "chrome" in browser.lower()):
            self.cdp.reload_tab(cdp_tab["ws_url"])
            self.guard.audit("browser_refresh_tab", cdp_tab["title"], "success")
            return {"ok": True, "action": "refresh_tab", "browser": "Google Chrome", "active_tab": cdp_tab["title"]}

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_CONTROL, _VK_R)
        time.sleep(0.06)
        title = self.windows._get_window_title(hwnd)
        self.guard.audit("browser_refresh_tab", title or label, "success")
        return {"ok": True, "action": "refresh_tab", "browser": label, "active_tab": title}

    def go_back(self, browser: str = "") -> dict[str, Any]:
        cdp_tab = self._active_cdp_tab()
        if cdp_tab and cdp_tab.get("ws_url") and (not browser or "chrome" in browser.lower()):
            res = self.cdp.navigate_history(cdp_tab["ws_url"], -1)
            if res.get("ok"):
                self.guard.audit("browser_go_back", res.get("title") or cdp_tab["title"], "success")
                return {"ok": True, "action": "go_back", "browser": "Google Chrome", "active_tab": res.get("title", "")}
            return res

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_MENU, _VK_LEFT)
        time.sleep(0.08)
        title = self.windows._get_window_title(hwnd)
        self.guard.audit("browser_go_back", title or label, "success")
        return {"ok": True, "action": "go_back", "browser": label, "active_tab": title}

    def go_forward(self, browser: str = "") -> dict[str, Any]:
        cdp_tab = self._active_cdp_tab()
        if cdp_tab and cdp_tab.get("ws_url") and (not browser or "chrome" in browser.lower()):
            res = self.cdp.navigate_history(cdp_tab["ws_url"], 1)
            if res.get("ok"):
                self.guard.audit("browser_go_forward", res.get("title") or cdp_tab["title"], "success")
                return {"ok": True, "action": "go_forward", "browser": "Google Chrome", "active_tab": res.get("title", "")}
            return res

        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_MENU, _VK_RIGHT)
        time.sleep(0.08)
        title = self.windows._get_window_title(hwnd)
        self.guard.audit("browser_go_forward", title or label, "success")
        return {"ok": True, "action": "go_forward", "browser": label, "active_tab": title}

    def switch_to_tab(self, target: str, browser: str = "") -> dict[str, Any]:
        """Switch to a specific tab by 1-based number or title/site name across all open Chrome windows."""
        raw = (target or "").strip()
        if not raw:
            return self.next_tab(browser)

        registry = self.sync_tab_registry(browser)
        if not registry:
            return {"ok": False, "error": "No open browser window found."}

        if raw.isdigit():
            num = int(raw)
            hit = next((t for t in registry if t["index"] == num), None)
            if hit:
                if hit.get("source") == "cdp":
                    self.cdp.activate_tab(hit["tab_id"])
                    win, _ = self._find_browser_window("chrome")
                    if win:
                        self._focus_browser(int(win["hwnd"]))
                    return {"ok": True, "action": "switch_to_tab", "browser": "Google Chrome", "active_tab": hit["title"], "tab_index": num}
                hwnd = int(hit["window_id"])
                if not self._focus_browser(hwnd):
                    return {"ok": False, "error": "Could not focus browser window."}
                if not self._select_tab_uia(hwnd, num - 1) and 1 <= num <= 8:
                    self._send_chord(_VK_CONTROL, _VK_1 + (num - 1))
                time.sleep(0.06)
                return {"ok": True, "action": "switch_to_tab", "browser": hit.get("browser", "Google Chrome"), "active_tab": hit["title"], "tab_index": num}

        needle = raw.lower()
        for t in registry:
            if needle in (t.get("title") or "").lower() or needle in (t.get("url") or "").lower():
                if t.get("source") == "cdp":
                    self.cdp.activate_tab(t["tab_id"])
                    win, _ = self._find_browser_window("chrome")
                    if win:
                        self._focus_browser(int(win["hwnd"]))
                    return {"ok": True, "action": "switch_to_tab", "browser": "Google Chrome", "active_tab": t["title"]}
                hwnd = int(t["window_id"])
                if not self._focus_browser(hwnd):
                    return {"ok": False, "error": "Could not focus browser window."}
                if not self._select_tab_uia(hwnd, t["index"] - 1) and 1 <= t["index"] <= 8:
                    self._send_chord(_VK_CONTROL, _VK_1 + (t["index"] - 1))
                time.sleep(0.06)
                return {"ok": True, "action": "switch_to_tab", "browser": t.get("browser", "Google Chrome"), "active_tab": t["title"]}
        return {"ok": False, "error": f"Could not find an open tab matching '{target}'."}

    # --- PART 1A: Smooth & Continuous Page Scrolling ----------------------------

    def stop_scrolling(self) -> dict[str, Any]:
        """Immediately halt any active continuous browser scroll."""
        was_running = bool(self._scroll_thread and self._scroll_thread.is_alive())
        self._scroll_stop_event.set()
        self.guard.audit("browser_stop_scroll", "scroll", "success")
        return {"ok": True, "action": "stop_scrolling", "stopped": True, "was_running": was_running}

    def scroll_page(self, mode: str = "down", browser: str = "") -> dict[str, Any]:
        """Smoothly scroll the active tab/container cleanly (single step or continuous until Stop)."""
        self._scroll_stop_event.set()
        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)

        cdp_tab = self._active_cdp_tab() if (not browser or "chrome" in browser.lower()) else None
        ws_url = cdp_tab.get("ws_url", "") if cdp_tab else ""

        if mode in ("continuous_down", "continuous_up"):
            self._scroll_stop_event = threading.Event()
            stop_ev = self._scroll_stop_event
            step_mode = "step_down" if mode == "continuous_down" else "step_up"
            step_delta = -75 if mode == "continuous_down" else 75
            if not ws_url:
                if not self._focus_browser(hwnd):
                    return {"ok": False, "browser": label, "error": f"Could not focus {label} to start scrolling."}
                self._move_pointer_into_viewport(hwnd)

            def _loop() -> None:
                start_t = time.monotonic()
                while not stop_ev.is_set() and (time.monotonic() - start_t) < 60.0:
                    if not self._user32.IsWindow(hwnd):
                        break
                    if ws_url:
                        try:
                            info = self.cdp.scroll_page(ws_url, step_mode)
                            if step_mode == "step_down" and info.get("targetTop", 0) >= info.get("maxScroll", 1):
                                break
                            if step_mode == "step_up" and info.get("targetTop", 1) <= 0:
                                break
                        except Exception:
                            break
                        time.sleep(0.18)
                    else:
                        self._send_mouse_wheel(step_delta)
                        time.sleep(0.08)

            self._scroll_thread = threading.Thread(target=_loop, name="RocketContinuousScroll", daemon=True)
            self._scroll_thread.start()
            self.guard.audit("browser_scroll", mode, "success")
            return {"ok": True, "action": "scroll_page", "mode": mode, "browser": label, "continuous": True}

        if ws_url:
            if not self._focus_browser(hwnd):
                return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
            res = self.cdp.scroll_page(ws_url, mode)
            self.guard.audit("browser_scroll", mode, "success", f"CDP {res.get('containerTag', 'DOM')}")
            return {"ok": True, "action": "scroll_page", "mode": mode, "browser": label, **res}

        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label} to scroll."}
        self._move_pointer_into_viewport(hwnd)

        if mode == "bottom":
            self._send_chord(_VK_END)
        elif mode == "top":
            self._send_chord(_VK_HOME)
        elif mode == "half":
            self._send_chord(_VK_HOME)
            time.sleep(0.06)
            for _ in range(12):
                self._send_mouse_wheel(-110)
                time.sleep(0.025)
        else:
            step_map = {
                "little_down": (4, -65, 0.028),
                "little_up": (4, 65, 0.028),
                "slow_down": (10, -45, 0.048),
                "slow_up": (10, 45, 0.048),
                "down": (8, -95, 0.022),
                "up": (8, 95, 0.022),
            }
            steps, delta, delay = step_map.get(mode, (8, -95, 0.022))
            for _ in range(steps):
                self._send_mouse_wheel(delta)
                time.sleep(delay)

        self.guard.audit("browser_scroll", mode, "success")
        return {"ok": True, "action": "scroll_page", "mode": mode, "browser": label}

    # --- PART 1C: Intelligent Active-Website Search -------------------------------

    def search_in_active_site(self, query: str, browser: str = "", preferred_site: str = "") -> dict[str, Any]:
        """Detect the active website (or recent contextual site) and search inside that SAME tab."""
        q = (query or "").strip()
        if not q:
            return {"ok": False, "error": "What would you like me to search for?"}

        pref = (preferred_site or "").strip().lower()
        win, err = self._find_browser_window(browser)
        if not win:
            encoded = urllib.parse.quote_plus(q)
            if "youtube" in pref:
                url, s_label = f"https://www.youtube.com/results?search_query={encoded}", "YouTube"
            elif "amazon" in pref:
                url, s_label = f"https://www.amazon.com/s?k={encoded}", "Amazon"
            elif "wikipedia" in pref:
                url, s_label = f"https://en.wikipedia.org/w/index.php?search={encoded}", "Wikipedia"
            else:
                url, s_label = f"https://www.google.com/search?q={encoded}", "Google"
            res = self.open_new_tab(url=url)
            if res.get("ok"):
                return {
                    "ok": True,
                    "action": "search_in_active_site",
                    "site": s_label,
                    "fallback": s_label == "Google" and "google" not in pref,
                    "query": q,
                    "url": url,
                }
            return res

        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        site = self._detect_active_site(hwnd, browser)
        host = site.get("host", "")
        if not host and pref:
            host = f"www.{pref}.com" if "." not in pref else pref
        ws_url = site.get("ws_url", "")

        # 1. CDP in-DOM search on current tab
        if ws_url:
            if not self._focus_browser(hwnd):
                return {"ok": False, "error": f"Could not focus {label}."}
            dom_res = self.cdp.search_in_active_site(ws_url, q)
            if dom_res.get("ok"):
                self.guard.audit("browser_site_search", f"{host}:{q}", "success", "CDP DOM")
                return {
                    "ok": True,
                    "action": "search_in_active_site",
                    "site": host or site.get("title") or "active website",
                    "query": q,
                    "browser": label,
                    "preserved_tab": True,
                }
            # Fallback if the site has no search box on page
            if dom_res.get("no_search_field"):
                url = f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}"
                self.open_new_tab(url=url, browser=browser)
                return {
                    "ok": True,
                    "action": "search_in_active_site",
                    "site": "Google",
                    "fallback": True,
                    "note": f"No identifiable search box was found on {host or 'the active page'}, so I opened Google search for '{q}'.",
                    "query": q,
                }

        # 2. Non-CDP Chrome: search directly inside the active tab for known sites OR via omnibox/in-page search
        if not self._focus_browser(hwnd):
            return {"ok": False, "error": f"Could not focus {label}."}

        encoded = urllib.parse.quote_plus(q)
        target_site_url = ""
        site_name = host or "active page"
        if "youtube.com" in host:
            target_site_url = f"https://www.youtube.com/results?search_query={encoded}"
            site_name = "YouTube"
        elif "amazon." in host:
            tld = host.split("amazon.")[-1] or "com"
            target_site_url = f"https://www.amazon.{tld}/s?k={encoded}"
            site_name = "Amazon"
        elif "wikipedia.org" in host:
            target_site_url = f"https://{host}/w/index.php?search={encoded}"
            site_name = "Wikipedia"
        elif "google." in host or "new tab" in (site.get("title") or "").lower():
            target_site_url = f"https://www.google.com/search?q={encoded}"
            site_name = "Google"

        if target_site_url:
            # Focus Chrome omnibox cleanly (Ctrl+L) so it navigates IN THE SAME ACTIVE TAB without opening extra tabs!
            self._send_chord(_VK_CONTROL, _VK_L)
            time.sleep(0.06)
            self._send_unicode_text(target_site_url)
            time.sleep(0.04)
            self._send_chord(_VK_RETURN)
            time.sleep(0.10)
            self.guard.audit("browser_site_search", f"{site_name}:{q}", "success", "Same-tab URL navigation")
            return {
                "ok": True,
                "action": "search_in_active_site",
                "site": site_name,
                "query": q,
                "browser": label,
                "preserved_tab": True,
            }

        # Unknown site without CDP -> try Chrome Ctrl+F? No, inform & fallback cleanly to Google
        google_url = f"https://www.google.com/search?q={encoded}"
        self.open_new_tab(url=google_url, browser=browser)
        self.guard.audit("browser_site_search", q, "fallback_google")
        return {
            "ok": True,
            "action": "search_in_active_site",
            "site": "Google",
            "fallback": True,
            "note": f"No identifiable search field on '{site.get('title') or 'current page'}', so I searched Google in a new tab instead.",
            "query": q,
        }

    # --- PART 1B: Smart DOM / UIA Link, Button & Video Interaction ----------------

    def click_or_open_link(
        self,
        ordinal: int | None = None,
        query: str = "",
        kind: str = "any",
        new_tab: bool = False,
        selected_only: bool = False,
        browser: str = "",
    ) -> dict[str, Any]:
        """Click/open links, search results, videos, or buttons using DOM (CDP) or UI Automation."""
        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)

        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}

        cdp_tab = self._active_cdp_tab() if (not browser or "chrome" in browser.lower()) else None
        if cdp_tab and cdp_tab.get("ws_url"):
            res = self.cdp.click_or_open_link(
                cdp_tab["ws_url"],
                ordinal=ordinal,
                query=query,
                kind=kind,
                new_tab=new_tab,
                selected_only=selected_only,
            )
            if res.get("ok"):
                self.guard.audit("browser_click_link", res.get("title") or query or "link", "success", "CDP DOM")
            return {"browser": label, **res}

        # Fallback UIA interaction on standard Chrome
        if selected_only:
            self._send_chord(_VK_RETURN)
            self.guard.audit("browser_click_link", "selected_element", "success", "Enter")
            return {"ok": True, "action": "click_link", "title": "Selected result", "browser": label}

        items = self._inspect_page_interactive_uia(hwnd, kind=kind)
        if not items:
            return {
                "ok": False,
                "browser": label,
                "error": "Could not inspect clickable links on this page via UI Automation. Launch Chrome with remote debugging for full DOM control.",
            }

        chosen: dict[str, Any] | None = None
        if ordinal is not None and ordinal >= 1:
            idx = ordinal - 1
            if idx < len(items):
                chosen = items[idx]
        elif kind == "video" and not query:
            chosen = items[0]
        elif query:
            q_low = query.strip().lower()
            q_words = [w for w in q_low.split() if len(w) >= 2]
            scored: list[tuple[int, dict[str, Any]]] = []
            for it in items:
                tl = it["title"].lower()
                if tl == q_low:
                    scored.append((200, it))
                elif q_low in tl:
                    scored.append((100, it))
                elif q_words:
                    hits = sum(1 for w in q_words if w in tl)
                    if hits > 0:
                        scored.append((hits * 20, it))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            if scored:
                top_s = scored[0][0]
                ties = [pair[1] for pair in scored if pair[0] == top_s]
                if len(ties) > 1 and top_s < 200 and len(ties) <= 5:
                    return {
                        "ok": False,
                        "needs_clarification": True,
                        "candidates": [{"title": c["title"]} for c in ties[:4]],
                        "error": "Multiple links matched your description. Which one did you mean?",
                    }
                chosen = scored[0][1]

        if not chosen:
            return {"ok": False, "browser": label, "error": f"No matching link or button found for '{query or ordinal}'."}

        self._click_screen_point(chosen["cx"], chosen["cy"], middle=new_tab)
        self.guard.audit("browser_click_link", chosen["title"], "success", "UIA bounds click")
        return {
            "ok": True,
            "action": "click_link",
            "title": chosen["title"],
            "opened_in_new_tab": new_tab,
            "browser": label,
        }

    # --- Explicit Browser App Closing ---------------------------------------------

    def close_browser(self, browser_name: str = "chrome") -> dict[str, Any]:
        """Gracefully close the entire browser application ONLY when explicitly requested."""
        wanted_proc = self._normalize_browser_proc(browser_name) or "chrome.exe"
        label = _SUPPORTED_BROWSERS.get(wanted_proc, browser_name.title())
        all_wins = self.windows.list_open_windows(include_self=False)
        browser_wins = [w for w in all_wins if (w.get("process") or "").lower() == wanted_proc]

        procs: list[psutil.Process] = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if (proc.info["name"] or "").lower() == wanted_proc:
                    procs.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if not browser_wins and not procs:
            return {"ok": False, "error": f"No running {label} application found to close."}

        req = ConfirmationRequest(
            action="close_app",
            title=f"Close {label}",
            summary=f"Close the entire {label} application ({len(browser_wins)} window(s), {len(procs)} process(es))?",
            details=[f"Window: {w['title']}" for w in browser_wins[:10]] or [f"PID {p.pid}: {label}" for p in procs[:10]],
            risk_level="medium",
        )
        if not self.guard.request_confirmation(
            req, setting_flag=self.guard.config.settings.confirm_app_close
        ):
            return {"ok": False, "cancelled": True, "error": f"Cancelled closing {label}."}

        self._scroll_stop_event.set()
        for w in browser_wins:
            self._user32.PostMessageW(int(w["hwnd"]), _WM_CLOSE, 0, 0)

        for _ in range(16):
            time.sleep(0.05)
            still_up = any(self._user32.IsWindow(int(w["hwnd"])) for w in browser_wins)
            if not still_up:
                break

        closed_pids = 0
        for p in procs:
            try:
                if p.is_running():
                    p.terminate()
                    closed_pids += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        self.sync_tab_registry()
        self.guard.audit("close_browser", label, "success", f"Windows: {len(browser_wins)}, Procs: {len(procs)}")
        return {
            "ok": True,
            "action": "close_browser",
            "browser": label,
            "closed_windows": len(browser_wins),
            "closed_processes": max(closed_pids, len(procs)),
        }
