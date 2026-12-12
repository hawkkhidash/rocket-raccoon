"""Dedicated Win32 desktop window management (minimize, maximize, restore, switch, hide, explicit close)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import time
from typing import Any

import psutil

from tools.permissions import ConfirmationRequest, PermissionGuard

# Win32 ShowWindow commands
_SW_HIDE = 0
_SW_SHOWNORMAL = 1
_SW_SHOWMAXIMIZED = 3
_SW_SHOW = 5
_SW_MINIMIZE = 6
_SW_RESTORE = 9

_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_WM_CLOSE = 0x0010

# Shell / desktop classes we must never treat as switchable user app windows
_SYSTEM_WINDOW_CLASSES = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Progman",
    "WorkerW",
    "Windows.UI.Core.CoreWindow",
}

_PROTECTED_PROCESS_NAMES = {
    "explorer.exe",  # Allow Explorer folder windows by class ("CabinetWClass"), block shell desktop
    "dwm.exe",
    "csrss.exe",
    "winlogon.exe",
    "services.exe",
    "lsass.exe",
}


class WindowController:
    """Safely inspects, switches, minimizes, maximizes, restores, hides, and closes Windows."""

    def __init__(self, guard: PermissionGuard) -> None:
        self.guard = guard
        self._self_hwnd: int = 0
        self._last_external_hwnd: int = 0
        if os.name == "nt":
            self._user32 = ctypes.windll.user32
            self._kernel32 = ctypes.windll.kernel32
        else:
            self._user32 = None
            self._kernel32 = None

    def set_self_hwnd(self, hwnd: int) -> None:
        """Register Rocket's own top-level HWND so 'other window' / 'rocket' target accurately."""
        self._self_hwnd = int(hwnd or 0)

    def note_foreground_window(self) -> None:
        """Record the active external window before Rocket captures focus if needed."""
        if not self._user32:
            return
        fg = int(self._user32.GetForegroundWindow() or 0)
        if fg and fg != self._self_hwnd and self._is_user_window(fg):
            self._last_external_hwnd = fg

    def _get_window_title(self, hwnd: int) -> str:
        if not self._user32 or not hwnd:
            return ""
        length = self._user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        self._user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()

    def _get_window_class(self, hwnd: int) -> str:
        if not self._user32 or not hwnd:
            return ""
        buf = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(hwnd, buf, 256)
        return buf.value.strip()

    def _get_window_process_name(self, hwnd: int) -> tuple[int, str]:
        if not self._user32 or not hwnd:
            return 0, ""
        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return 0, ""
        try:
            return int(pid.value), psutil.Process(pid.value).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return int(pid.value), ""

    def _is_user_window(self, hwnd: int) -> bool:
        if not self._user32 or not hwnd or not self._user32.IsWindow(hwnd):
            return False
        if not self._user32.IsWindowVisible(hwnd):
            return False
        cls = self._get_window_class(hwnd)
        if cls in _SYSTEM_WINDOW_CLASSES:
            return False
        ex_style = self._user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        if ex_style & _WS_EX_TOOLWINDOW:
            return False
        title = self._get_window_title(hwnd)
        return bool(title)

    def list_open_windows(self, include_self: bool = False) -> list[dict[str, Any]]:
        """Enumerate visible top-level desktop windows in Z-order."""
        if not self._user32:
            return []
        windows: list[dict[str, Any]] = []
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd: int, _lparam: int) -> bool:
            if not self._is_user_window(hwnd):
                return True
            if not include_self and hwnd == self._self_hwnd:
                return True
            title = self._get_window_title(hwnd)
            pid, proc_name = self._get_window_process_name(hwnd)
            windows.append(
                {
                    "hwnd": int(hwnd),
                    "title": title,
                    "process": proc_name,
                    "pid": pid,
                    "minimized": bool(self._user32.IsIconic(hwnd)),
                    "maximized": bool(self._user32.IsZoomed(hwnd)),
                }
            )
            return True

        self._user32.EnumWindows(enum_proc(_cb), 0)
        return windows

    def _resolve_target_window(self, target: str = "", prefer_external: bool = False) -> tuple[dict[str, Any] | None, str]:
        """Identify the target window clearly by name/process, active foreground, or 'rocket'/'other'."""
        if not self._user32:
            return None, "Window controls are only supported on Windows."

        raw = (target or "").strip().strip('"').strip("'")
        low = raw.lower()

        if low in ("rocket", "rocket raccoon", "yourself", "this app"):
            if self._self_hwnd and self._user32.IsWindow(self._self_hwnd):
                pid, pname = self._get_window_process_name(self._self_hwnd)
                return {
                    "hwnd": self._self_hwnd,
                    "title": self._get_window_title(self._self_hwnd) or "Rocket Raccoon",
                    "process": pname,
                    "pid": pid,
                }, ""
            return None, "Rocket's window handle is unavailable."

        # Explicit active/current window request
        if not low or low in ("this window", "current window", "active window", "this", "current", "window", "it"):
            fg = int(self._user32.GetForegroundWindow() or 0)
            if prefer_external and fg == self._self_hwnd:
                fg = 0
            if fg and self._user32.IsWindow(fg) and self._get_window_class(fg) not in _SYSTEM_WINDOW_CLASSES:
                if not prefer_external or fg != self._self_hwnd:
                    pid, pname = self._get_window_process_name(fg)
                    return {
                        "hwnd": fg,
                        "title": self._get_window_title(fg) or pname or "Active Window",
                        "process": pname,
                        "pid": pid,
                    }, ""
            if self._last_external_hwnd and self._is_user_window(self._last_external_hwnd):
                pid, pname = self._get_window_process_name(self._last_external_hwnd)
                return {
                    "hwnd": self._last_external_hwnd,
                    "title": self._get_window_title(self._last_external_hwnd),
                    "process": pname,
                    "pid": pid,
                }, ""
            externals = self.list_open_windows(include_self=False)
            if externals:
                return externals[0], ""
            return None, "No active window found to control."

        # Switch to next/other open window
        if low in ("other", "other window", "next", "next window", "previous", "previous window"):
            fg = int(self._user32.GetForegroundWindow() or 0)
            externals = self.list_open_windows(include_self=False)
            candidates = [w for w in externals if w["hwnd"] != fg]
            if candidates:
                return candidates[0], ""
            if externals:
                return externals[0], ""
            return None, "No other open desktop windows found."

        # Named window lookup (match window title OR process stem)
        all_wins = self.list_open_windows(include_self=True)
        exact_hits: list[dict[str, Any]] = []
        partial_hits: list[dict[str, Any]] = []
        needle = low[:-4] if low.endswith(".exe") else low
        for win in all_wins:
            title_l = win["title"].lower()
            proc_l = win["process"].lower()
            proc_stem = proc_l[:-4] if proc_l.endswith(".exe") else proc_l
            if needle == title_l or needle == proc_stem:
                exact_hits.append(win)
            elif needle in title_l or needle in proc_stem:
                partial_hits.append(win)

        if exact_hits:
            return exact_hits[0], ""
        if partial_hits:
            return partial_hits[0], ""
        return None, f"No open window found matching '{raw}'."

    def _activate_hwnd(self, hwnd: int) -> bool:
        """Reliably bring a window to foreground across Windows focus-lock restrictions."""
        if not self._user32 or not hwnd:
            return False
        if self._user32.IsIconic(hwnd):
            self._user32.ShowWindow(hwnd, _SW_RESTORE)
        fg = int(self._user32.GetForegroundWindow() or 0)
        cur_tid = self._kernel32.GetCurrentThreadId()
        fg_tid = self._user32.GetWindowThreadProcessId(fg, None) if fg else 0
        tgt_tid = self._user32.GetWindowThreadProcessId(hwnd, None)
        attached_fg = False
        attached_tgt = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(self._user32.AttachThreadInput(cur_tid, fg_tid, True))
            if tgt_tid and tgt_tid != cur_tid:
                attached_tgt = bool(self._user32.AttachThreadInput(cur_tid, tgt_tid, True))
            self._user32.ShowWindow(hwnd, _SW_SHOW)
            self._user32.BringWindowToTop(hwnd)
            ok = bool(self._user32.SetForegroundWindow(hwnd))
        finally:
            if attached_tgt:
                self._user32.AttachThreadInput(cur_tid, tgt_tid, False)
            if attached_fg:
                self._user32.AttachThreadInput(cur_tid, fg_tid, False)
        return ok or int(self._user32.GetForegroundWindow() or 0) == hwnd

    def minimize_window(self, target: str = "") -> dict[str, Any]:
        """Minimize the target or active window cleanly without closing its process."""
        win, err = self._resolve_target_window(target)
        if not win:
            return {"ok": False, "error": err}
        hwnd = win["hwnd"]
        self._user32.ShowWindow(hwnd, _SW_MINIMIZE)
        time.sleep(0.06)
        verified = bool(self._user32.IsIconic(hwnd))
        if not verified:
            self.guard.audit("minimize_window", win["title"], "failed", "Window did not minimize")
            return {
                "ok": False,
                "window": win["title"],
                "error": f"Attempted to minimize '{win['title']}', but Windows reported it is not minimized.",
            }
        self.guard.audit("minimize_window", win["title"], "success")
        return {"ok": True, "action": "minimize", "window": win["title"], "hwnd": hwnd, "verified": True}

    def maximize_window(self, target: str = "") -> dict[str, Any]:
        """Maximize the target or active window cleanly without closing it."""
        win, err = self._resolve_target_window(target)
        if not win:
            return {"ok": False, "error": err}
        hwnd = win["hwnd"]
        if self._user32.IsIconic(hwnd):
            self._user32.ShowWindow(hwnd, _SW_RESTORE)
        self._user32.ShowWindow(hwnd, _SW_SHOWMAXIMIZED)
        time.sleep(0.06)
        verified = bool(self._user32.IsZoomed(hwnd))
        if not verified:
            self.guard.audit("maximize_window", win["title"], "failed", "Window did not maximize")
            return {
                "ok": False,
                "window": win["title"],
                "error": f"Attempted to maximize '{win['title']}', but Windows reports it cannot be maximized or is unchanged.",
            }
        self.guard.audit("maximize_window", win["title"], "success")
        return {"ok": True, "action": "maximize", "window": win["title"], "hwnd": hwnd, "verified": True}

    def restore_window(self, target: str = "") -> dict[str, Any]:
        """Restore a minimized or maximized window to normal size and bring it into view."""
        win, err = self._resolve_target_window(target)
        if not win:
            return {"ok": False, "error": err}
        hwnd = win["hwnd"]
        self._user32.ShowWindow(hwnd, _SW_RESTORE)
        self._activate_hwnd(hwnd)
        time.sleep(0.06)
        verified = bool(self._user32.IsWindow(hwnd)) and not bool(self._user32.IsIconic(hwnd))
        if not verified:
            self.guard.audit("restore_window", win["title"], "failed", "Window remained minimized")
            return {
                "ok": False,
                "window": win["title"],
                "error": f"Could not restore '{win['title']}' from minimized state.",
            }
        self.guard.audit("restore_window", win["title"], "success")
        return {"ok": True, "action": "restore", "window": win["title"], "hwnd": hwnd, "verified": True}

    def switch_window(self, target: str = "") -> dict[str, Any]:
        """Switch focus to another open desktop window (or named application window)."""
        raw = (target or "").strip() or "other window"
        win, err = self._resolve_target_window(raw, prefer_external=True)
        if not win:
            return {"ok": False, "error": err}
        hwnd = win["hwnd"]
        self._activate_hwnd(hwnd)
        time.sleep(0.06)
        fg_now = int(self._user32.GetForegroundWindow() or 0)
        verified = (fg_now == hwnd) or not bool(self._user32.IsIconic(hwnd))
        if not verified:
            self.guard.audit("switch_window", win["title"], "failed")
            return {"ok": False, "window": win["title"], "error": f"Failed to focus '{win['title']}'."}
        self.guard.audit("switch_window", win["title"], "success")
        return {"ok": True, "action": "switch", "window": win["title"], "hwnd": hwnd, "verified": fg_now == hwnd}

    def hide_window(self, target: str = "") -> dict[str, Any]:
        """Explicitly hide an application window (only when user explicitly says hide)."""
        win, err = self._resolve_target_window(target)
        if not win:
            return {"ok": False, "error": err}
        hwnd = win["hwnd"]
        if win["process"].lower() in _PROTECTED_PROCESS_NAMES and self._get_window_class(hwnd) in _SYSTEM_WINDOW_CLASSES:
            return {"ok": False, "error": "Cannot hide a protected Windows shell window."}
        self._user32.ShowWindow(hwnd, _SW_HIDE)
        time.sleep(0.05)
        verified = not bool(self._user32.IsWindowVisible(hwnd))
        if not verified:
            self.guard.audit("hide_window", win["title"], "failed")
            return {"ok": False, "window": win["title"], "error": f"Failed to hide '{win['title']}'."}
        self.guard.audit("hide_window", win["title"], "success")
        return {"ok": True, "action": "hide", "window": win["title"], "hwnd": hwnd, "verified": True}

    def close_window(self, target: str = "") -> dict[str, Any]:
        """Send WM_CLOSE to close an explicit target window cleanly (never called for minimize/maximize)."""
        win, err = self._resolve_target_window(target)
        if not win:
            return {"ok": False, "error": err}
        hwnd = win["hwnd"]
        cls = self._get_window_class(hwnd)
        if cls in _SYSTEM_WINDOW_CLASSES:
            return {"ok": False, "error": "Refusing to close protected Windows shell."}

        if self.guard.config.settings.confirm_app_close:
            approved = self.guard.request_confirmation(
                ConfirmationRequest(
                    action="close_window",
                    title="Confirm Close Window",
                    summary=f"Close window '{win['title']}'?",
                    details=[f"Title: {win['title']}", f"Process: {win['process'] or 'Unknown'}"],
                    risk_level="medium",
                ),
                setting_flag=True,
            )
            if not approved:
                return {"ok": False, "cancelled": True, "error": "Window close cancelled by user."}

        self._user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        # Wait up to 450ms to verify window closed cleanly
        closed = False
        for _ in range(9):
            time.sleep(0.05)
            if not self._user32.IsWindow(hwnd) or not self._user32.IsWindowVisible(hwnd):
                closed = True
                break
        if not closed:
            self.guard.audit("close_window", win["title"], "pending_or_prompted")
            return {
                "ok": False,
                "window": win["title"],
                "error": f"Sent close request to '{win['title']}', though the window is still open (it may be prompting to save changes).",
            }
        self.guard.audit("close_window", win["title"], "success")
        return {"ok": True, "action": "close", "window": win["title"], "hwnd": hwnd, "verified": True}
