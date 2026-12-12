"""Dedicated Windows browser and tab automation controller using Win32 SendInput and UI Automation."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import time
import urllib.parse
import webbrowser
from typing import Any

import psutil

from tools.app_control import AppController
from tools.permissions import ConfirmationRequest, PermissionGuard
from tools.window_control import WindowController

# Virtual key codes for browser shortcuts
_VK_BACK = 0x08
_VK_TAB = 0x09
_VK_CONTROL = 0x11
_VK_SHIFT = 0x10
_VK_MENU = 0x12  # Alt
_VK_LEFT = 0x25
_VK_RIGHT = 0x27
_VK_1 = 0x31
_VK_9 = 0x39
_VK_R = 0x52
_VK_T = 0x54
_VK_W = 0x57

_EXTENDED_VKS = {_VK_LEFT, _VK_RIGHT}

_INPUT_KEYBOARD = 1
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_WM_CLOSE = 0x0010

# UI Automation IDs (built-in Windows UIAutomationCore.dll)
_UIA_CONTROL_TYPE_PROPERTY_ID = 30003
_UIA_SELECTION_ITEM_IS_SELECTED_PROPERTY_ID = 30079
_UIA_TAB_ITEM_CONTROL_TYPE_ID = 50019
_UIA_BUTTON_CONTROL_TYPE_ID = 50000
_UIA_SELECTION_ITEM_PATTERN_ID = 10010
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
    """Safely controls browser tabs and navigation without confusing tab closing with quitting the browser."""

    def __init__(
        self,
        guard: PermissionGuard,
        windows: WindowController,
        apps: AppController,
    ) -> None:
        self.guard = guard
        self.windows = windows
        self.apps = apps
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None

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

    def _find_browser_window(self, browser_hint: str = "") -> tuple[dict[str, Any] | None, str]:
        """Locate the active or most recently used browser window cleanly."""
        if not self._user32:
            return None, "Browser control is only supported on Windows."

        wanted_proc = self._normalize_browser_proc(browser_hint)
        all_wins = self.windows.list_open_windows(include_self=False)
        browser_wins = [
            w for w in all_wins if (w.get("process") or "").lower() in _SUPPORTED_BROWSERS
        ]
        if wanted_proc:
            filtered = [w for w in browser_wins if (w.get("process") or "").lower() == wanted_proc]
            if not filtered:
                label = _SUPPORTED_BROWSERS.get(wanted_proc, browser_hint or "browser")
                return None, f"No open {label} window found."
            browser_wins = filtered

        if not browser_wins:
            return None, "No open browser window found (Chrome, Edge, Brave, Firefox, or Opera)."

        # Prefer active foreground window if it matches
        fg = int(self._user32.GetForegroundWindow() or 0)
        for w in browser_wins:
            if w["hwnd"] == fg:
                return w, ""

        # Next prefer the last external foreground window Rocket recorded before activation
        last_ext = getattr(self.windows, "_last_external_hwnd", 0)
        for w in browser_wins:
            if w["hwnd"] == last_ext:
                return w, ""

        # Otherwise pick top-most non-minimized browser window in Z-order (fallback to first)
        non_min = [w for w in browser_wins if not w.get("minimized")]
        return (non_min[0] if non_min else browser_wins[0]), ""

    def _focus_browser(self, hwnd: int) -> bool:
        """Activate and verify foreground ownership before dispatching any keyboard shortcut."""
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

    # --- Keyboard Input Dispatch --------------------------------------------------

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

    # --- UI Automation Tab Inspection --------------------------------------------

    def _inspect_tabs_uia(self, hwnd: int) -> list[dict[str, Any]] | None:
        """Read open tabs cleanly via built-in Windows UIAutomationCore.dll. Returns None if unavailable."""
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
                cond = uia.CreatePropertyCondition(
                    _UIA_CONTROL_TYPE_PROPERTY_ID,
                    _UIA_TAB_ITEM_CONTROL_TYPE_ID,
                )
                found = el.FindAll(_TREE_SCOPE_DESCENDANTS, cond)
                count = int(found.Length) if found else 0
                if count > 0:
                    tabs: list[dict[str, Any]] = []
                    for idx in range(count):
                        item = found.GetElement(idx)
                        name = (item.CurrentName or "").strip()
                        is_sel = False
                        try:
                            val = item.GetCurrentPropertyValue(_UIA_SELECTION_ITEM_IS_SELECTED_PROPERTY_ID)
                            is_sel = bool(val)
                        except Exception:
                            is_sel = False
                        tabs.append(
                            {
                                "index": idx + 1,
                                "name": name or f"Tab {idx + 1}",
                                "selected": is_sel,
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

    def _active_tab_title(self, hwnd: int, tabs: list[dict[str, Any]] | None = None) -> str:
        if tabs:
            for t in tabs:
                if t.get("selected"):
                    return str(t.get("name") or "")
            return str(tabs[0].get("name") or "")
        return self.windows._get_window_title(hwnd)

    def _select_tab_uia(self, hwnd: int, index_zero_based: int) -> bool:
        """Select a tab item via UI Automation SelectionItemPattern when >8 tabs or exact tab needed."""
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
            cond = uia.CreatePropertyCondition(
                _UIA_CONTROL_TYPE_PROPERTY_ID,
                _UIA_TAB_ITEM_CONTROL_TYPE_ID,
            )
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

    # --- Last-Tab Protection Helper ----------------------------------------------

    def _close_single_tab_safely(self, hwnd: int, target_index_1based: int = 1) -> dict[str, Any]:
        """Close a tab when only 1 tab remains without shutting down Chrome/Edge."""
        self._send_chord(_VK_CONTROL, _VK_T)
        time.sleep(0.10)
        # Try selecting the original tab explicitly before closing it so the fresh New Tab remains open
        selected = self._select_tab_uia(hwnd, max(0, target_index_1based - 1))
        if not selected:
            self._send_chord(_VK_CONTROL, _VK_1)
        time.sleep(0.06)
        self._send_chord(_VK_CONTROL, _VK_W)
        time.sleep(0.08)
        alive = bool(self._user32.IsWindow(hwnd))
        return {
            "alive": alive,
            "preserved_browser_with_new_tab": alive,
        }

    # --- Public Browser & Tab Actions ---------------------------------------------

    def close_current_tab(self, browser: str = "") -> dict[str, Any]:
        """Close ONLY the active tab in the browser—never shutting down the browser application."""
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
            self.guard.audit("browser_close_tab", before_title or label, "success", "Preserved window with New Tab")
            return {
                "ok": True,
                "action": "close_current_tab",
                "browser": label,
                "closed_tab": before_title,
                "remaining_tabs": 1,
                "browser_kept_open": True,
            }

        self._send_chord(_VK_CONTROL, _VK_W)
        time.sleep(0.08)
        if not self._user32.IsWindow(hwnd):
            self.guard.audit("browser_close_tab", before_title or label, "failed", "Browser window closed")
            return {"ok": False, "browser": label, "error": f"{label} window closed after Ctrl+W."}

        after_tabs = self._inspect_tabs_uia(hwnd)
        remaining = len(after_tabs) if after_tabs is not None else None
        self.guard.audit("browser_close_tab", before_title or label, "success")
        return {
            "ok": True,
            "action": "close_current_tab",
            "browser": label,
            "closed_tab": before_title,
            "remaining_tabs": remaining,
            "browser_kept_open": True,
        }

    def close_last_tab(self, browser: str = "") -> dict[str, Any]:
        """Close the rightmost / most recently opened tab without shutting down Chrome."""
        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)

        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label} to close the last tab."}

        before_tabs = self._inspect_tabs_uia(hwnd)
        if before_tabs is not None and len(before_tabs) <= 1:
            before_title = before_tabs[0]["name"] if before_tabs else self.windows._get_window_title(hwnd)
            guard_res = self._close_single_tab_safely(hwnd, target_index_1based=1)
            if not guard_res["alive"]:
                return {"ok": False, "browser": label, "error": f"{label} closed unexpectedly."}
            self.guard.audit("browser_close_last_tab", before_title, "success", "Preserved window with New Tab")
            return {
                "ok": True,
                "action": "close_last_tab",
                "browser": label,
                "closed_tab": before_title,
                "remaining_tabs": 1,
                "browser_kept_open": True,
            }

        last_title = before_tabs[-1]["name"] if before_tabs else ""
        # Activate rightmost tab (Ctrl+9 selects the last tab in Chrome, Edge, Firefox, Brave, Opera)
        self._send_chord(_VK_CONTROL, _VK_9)
        time.sleep(0.06)
        self._send_chord(_VK_CONTROL, _VK_W)
        time.sleep(0.08)
        if not self._user32.IsWindow(hwnd):
            return {"ok": False, "browser": label, "error": f"{label} closed unexpectedly."}

        after_tabs = self._inspect_tabs_uia(hwnd)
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

        # Open 1 fresh New Tab at the end so closing every original tab never quits the browser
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
        """Switch to the next browser tab (Ctrl+Tab)."""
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
        self.guard.audit("browser_next_tab", title or label, "success")
        return {"ok": True, "action": "next_tab", "browser": label, "active_tab": title}

    def previous_tab(self, browser: str = "") -> dict[str, Any]:
        """Switch to the previous browser tab (Ctrl+Shift+Tab)."""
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
        self.guard.audit("browser_previous_tab", title or label, "success")
        return {"ok": True, "action": "previous_tab", "browser": label, "active_tab": title}

    def reopen_closed_tab(self, browser: str = "") -> dict[str, Any]:
        """Restore the most recently closed browser tab (Ctrl+Shift+T)."""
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
        self.guard.audit("browser_reopen_tab", title or label, "success")
        return {
            "ok": True,
            "action": "reopen_closed_tab",
            "browser": label,
            "active_tab": title,
            "tab_count": len(after_tabs) if after_tabs is not None else None,
        }

    def open_new_tab(self, url: str = "", browser: str = "") -> dict[str, Any]:
        """Open a new tab in the active browser, or launch the browser if none is open."""
        raw_url = (url or "").strip()
        if raw_url:
            if not raw_url.startswith(("http://", "https://")):
                raw_url = "https://" + raw_url
            parsed = urllib.parse.urlparse(raw_url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                return {"ok": False, "error": f"Invalid URL: '{url}'."}
            try:
                webbrowser.open_new_tab(raw_url)
                self.guard.audit("browser_new_tab", raw_url, "success")
                return {"ok": True, "action": "open_new_tab", "url": raw_url, "browser": "Default Browser"}
            except Exception as exc:
                return {"ok": False, "error": f"Could not open URL in new tab: {exc}"}

        win, _err = self._find_browser_window(browser)
        if not win:
            launch_target = (browser or "").strip() or "chrome"
            res = self.apps.open_app(launch_target)
            if res.get("ok"):
                self.guard.audit("browser_new_tab", launch_target, "success", "Launched browser")
                return {"ok": True, "action": "open_new_tab", "browser": res.get("app", launch_target).title(), "launched": True}
            webbrowser.open_new_tab("about:blank")
            self.guard.audit("browser_new_tab", "about:blank", "success")
            return {"ok": True, "action": "open_new_tab", "browser": "Default Browser", "launched": True}

        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}
        self._send_chord(_VK_CONTROL, _VK_T)
        time.sleep(0.08)
        after_tabs = self._inspect_tabs_uia(hwnd)
        self.guard.audit("browser_new_tab", label, "success")
        return {
            "ok": True,
            "action": "open_new_tab",
            "browser": label,
            "tab_count": len(after_tabs) if after_tabs is not None else None,
        }

    def refresh_tab(self, browser: str = "") -> dict[str, Any]:
        """Reload the currently active browser tab (Ctrl+R)."""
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
        """Navigate back to the previous page in the active tab (Alt+Left)."""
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
        """Navigate forward to the next page in the active tab (Alt+Right)."""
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

    def list_tabs(self, browser: str = "") -> dict[str, Any]:
        """List currently open browser tabs (when exposed via UI Automation)."""
        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        tabs = self._inspect_tabs_uia(hwnd)
        if tabs is None:
            return {
                "ok": True,
                "browser": label,
                "active_window_title": win["title"],
                "tabs": [],
                "note": "Tab strip details were unavailable via UI Automation; showing active window title.",
            }
        return {"ok": True, "browser": label, "tab_count": len(tabs), "tabs": tabs}

    def switch_to_tab(self, target: str, browser: str = "") -> dict[str, Any]:
        """Switch to a specific tab by 1-based number or title substring."""
        win, err = self._find_browser_window(browser)
        if not win:
            return {"ok": False, "error": err}
        hwnd = int(win["hwnd"])
        label = self._browser_label(win)
        raw = (target or "").strip()
        if not raw:
            return self.next_tab(browser)
        if not self._focus_browser(hwnd):
            return {"ok": False, "browser": label, "error": f"Could not focus {label}."}

        if raw.isdigit():
            num = int(raw)
            if 1 <= num <= 8:
                self._send_chord(_VK_CONTROL, _VK_1 + (num - 1))
                time.sleep(0.06)
                return {"ok": True, "action": "switch_to_tab", "browser": label, "tab_index": num}
            if num >= 9 and self._select_tab_uia(hwnd, num - 1):
                time.sleep(0.06)
                return {"ok": True, "action": "switch_to_tab", "browser": label, "tab_index": num}

        tabs = self._inspect_tabs_uia(hwnd) or []
        needle = raw.lower()
        for t in tabs:
            if needle in t["name"].lower():
                if self._select_tab_uia(hwnd, t["index"] - 1):
                    time.sleep(0.06)
                    return {"ok": True, "action": "switch_to_tab", "browser": label, "active_tab": t["name"]}
                if 1 <= t["index"] <= 8:
                    self._send_chord(_VK_CONTROL, _VK_1 + (t["index"] - 1))
                    time.sleep(0.06)
                    return {"ok": True, "action": "switch_to_tab", "browser": label, "active_tab": t["name"]}
        return {"ok": False, "browser": label, "error": f"Could not find an open tab matching '{target}'."}

    def close_browser(self, browser_name: str = "chrome") -> dict[str, Any]:
        """Gracefully close the entire browser application ONLY when explicitly requested."""
        wanted_proc = self._normalize_browser_proc(browser_name) or "chrome.exe"
        label = _SUPPORTED_BROWSERS.get(wanted_proc, browser_name.title())
        all_wins = self.windows.list_open_windows(include_self=False)
        browser_wins = [w for w in all_wins if (w.get("process") or "").lower() == wanted_proc]

        # Check running processes too (e.g. if browser windows are minimized/tray)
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

        # Send WM_CLOSE cleanly to top-level windows first so Chrome saves session state without crash dialogs
        for w in browser_wins:
            self._user32.PostMessageW(int(w["hwnd"]), _WM_CLOSE, 0, 0)

        for _ in range(16):
            time.sleep(0.05)
            still_up = any(self._user32.IsWindow(int(w["hwnd"])) for w in browser_wins)
            if not still_up:
                break

        # Terminate any lingering background processes only after clean WM_CLOSE
        closed_pids = 0
        for p in procs:
            try:
                if p.is_running():
                    p.terminate()
                    closed_pids += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        self.guard.audit("close_browser", label, "success", f"Windows: {len(browser_wins)}, Procs: {len(procs)}")
        return {
            "ok": True,
            "action": "close_browser",
            "browser": label,
            "closed_windows": len(browser_wins),
            "closed_processes": max(closed_pids, len(procs)),
        }
