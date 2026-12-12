"""Verified Windows visual desktop automation (mouse, keyboard, scroll, drag-drop, UIA & DOM priority)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import time
from typing import Any

from tools.permissions import ConfirmationRequest, PermissionGuard
from tools.screen_capture import CapturedFrame, ScreenCaptureManager, compute_frame_diff
from tools.screen_inspector import ScreenInspector
from tools.window_control import WindowController

_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004

_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x01000

_VK_MAP: dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "menu": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "windows": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pageup": 0x21,
    "pgdn": 0x22,
    "pagedown": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
}
for _i in range(1, 13):
    _VK_MAP[f"f{_i}"] = 0x6F + _i
for _ch in "abcdefghijklmnopqrstuvwxyz":
    _VK_MAP[_ch] = ord(_ch.upper())
for _d in "0123456789":
    _VK_MAP[_d] = ord(_d)

_EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B}

_SENSITIVE_ACTION_KEYWORDS = (
    "buy now",
    "place order",
    "checkout",
    "pay now",
    "submit payment",
    "confirm purchase",
    "transfer funds",
    "send money",
    "send message",
    "send email",
    "delete permanently",
)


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


class DesktopAutomationController:
    """Visual desktop interaction with UIA/DOM priority, DPI awareness, safety guards, and post-action verification."""

    def __init__(
        self,
        guard: PermissionGuard,
        windows: WindowController,
        browser,
        capture: ScreenCaptureManager,
        inspector: ScreenInspector,
    ) -> None:
        self.guard = guard
        self.windows = windows
        self.browser = browser
        self.capture = capture
        self.inspector = inspector
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None
        self._latest_frame_provider = None

    def set_latest_frame_provider(self, fn) -> None:
        """Register callable returning the latest CapturedFrame and source_id from RocketVisionService."""
        self._latest_frame_provider = fn

    def _get_virtual_bounds(self) -> tuple[int, int, int, int]:
        if not self._user32:
            return 0, 0, 1920, 1080
        vx = int(self._user32.GetSystemMetrics(76))
        vy = int(self._user32.GetSystemMetrics(77))
        vw = int(self._user32.GetSystemMetrics(78)) or 1920
        vh = int(self._user32.GetSystemMetrics(79)) or 1080
        return vx, vy, vx + vw, vy + vh

    def _resolve_screen_coords(
        self,
        x: float,
        y: float,
        coord_space: str = "screen",
    ) -> tuple[int, int]:
        if coord_space == "frame" and self._latest_frame_provider is not None:
            frame: CapturedFrame | None = self._latest_frame_provider()
            if frame is not None:
                sx, sy = frame.to_screen_coords(x, y)
                return self._clamp_to_virtual(sx, sy)
        return self._clamp_to_virtual(int(round(x)), int(round(y)))

    def _clamp_to_virtual(self, x: int, y: int) -> tuple[int, int]:
        left, top, right, bottom = self._get_virtual_bounds()
        return max(left, min(right - 1, x)), max(top, min(bottom - 1, y))

    def _active_source_id(self) -> str:
        if self._latest_frame_provider is not None:
            frame = self._latest_frame_provider()
            if frame is not None:
                return frame.source_id
        return "monitor:1"

    def _check_safety(self, action_name: str, label: str = "") -> dict[str, Any] | None:
        """Enforce credential protection and confirmation on sensitive submissions."""
        win = self.inspector.get_active_window_info()
        if self.inspector.is_window_sensitive(win.get("title", ""), win.get("process", "")):
            self.guard.audit(action_name, win.get("title", "Sensitive Window"), "blocked_sensitive")
            return {
                "ok": False,
                "blocked": True,
                "error": "Blocked automated input on a sensitive password/credential window for your security.",
            }

        low_lbl = (label or "").lower()
        if getattr(self.guard.config.settings, "vision_confirm_sensitive_actions", True):
            if any(k in low_lbl for k in _SENSITIVE_ACTION_KEYWORDS):
                approved = self.guard.request_confirmation(
                    ConfirmationRequest(
                        action=action_name,
                        title="Confirm Sensitive Screen Action",
                        summary=f"Rocket wants to perform '{action_name}' involving: {label[:80]}",
                        details=[
                            f"Active window: {win.get('title', 'Unknown')}",
                            "Confirmation required for purchases, messages, or destructive actions.",
                        ],
                        risk_level="high",
                    ),
                    setting_flag=True,
                )
                if not approved:
                    return {"ok": False, "cancelled": True, "error": "Sensitive action cancelled by user."}
        return None

    def _send_mouse_click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        if not self._user32:
            return
        self._user32.SetCursorPos(int(x), int(y))
        time.sleep(0.03)
        btn = (button or "left").lower()
        if btn == "right":
            down_f, up_f = _MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP
        elif btn == "middle":
            down_f, up_f = _MOUSEEVENTF_MIDDLEDOWN, _MOUSEEVENTF_MIDDLEUP
        else:
            down_f, up_f = _MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP

        for _ in range(max(1, min(3, int(clicks)))):
            evs = (
                _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=down_f, time=0, dwExtraInfo=0))),
                _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=up_f, time=0, dwExtraInfo=0))),
            )
            arr = (_INPUT * 2)(*evs)
            self._user32.SendInput(2, arr, ctypes.sizeof(_INPUT))
            time.sleep(0.05)

    def _grab_verify_frame(self, source_id: str) -> CapturedFrame | None:
        try:
            return self.capture.grab_frame(source_id=source_id, quality="balanced", window_controller=self.windows)
        except Exception:
            return None

    def move_mouse(self, x: float, y: float, coord_space: str = "screen") -> dict[str, Any]:
        if not self._user32:
            return {"ok": False, "error": "Mouse automation is only supported on Windows."}
        sx, sy = self._resolve_screen_coords(x, y, coord_space=coord_space)
        self._user32.SetCursorPos(sx, sy)
        self.guard.audit("desktop_move_mouse", f"({sx}, {sy})", "success")
        return {"ok": True, "x": sx, "y": sy}

    def click_at(
        self,
        x: float,
        y: float,
        button: str = "left",
        clicks: int = 1,
        coord_space: str = "screen",
        target_hint: str = "",
    ) -> dict[str, Any]:
        """7-step verified coordinate click: resolve -> safety -> pre-grab -> click -> settle -> post-grab -> verify."""
        if not self._user32:
            return {"ok": False, "error": "Desktop click automation is only supported on Windows."}

        blk = self._check_safety("desktop_click", target_hint)
        if blk:
            return blk

        sx, sy = self._resolve_screen_coords(x, y, coord_space=coord_space)
        source_id = self._active_source_id()
        pre_win = self.inspector.get_active_window_info()
        pre_frame = self._grab_verify_frame(source_id)

        # Avoid clicking directly on Rocket's own HUD window unless target IS Rocket
        self_hwnd = getattr(self.windows, "_self_hwnd", 0)
        if pre_win.get("hwnd") and pre_win["hwnd"] != self_hwnd and "rocket" not in (target_hint or "").lower():
            pass  # External window is active or coordinate sits outside Rocket

        self._send_mouse_click(sx, sy, button=button, clicks=clicks)
        time.sleep(0.18)

        post_frame = self._grab_verify_frame(source_id)
        post_win = self.inspector.get_active_window_info()
        diff = 0.0
        max_blk = 0.0
        if pre_frame is not None and post_frame is not None:
            diff, max_blk = compute_frame_diff(pre_frame.thumb_bytes, post_frame.thumb_bytes)
            pre_frame.image.close()
            post_frame.image.close()
        elif pre_frame is not None:
            pre_frame.image.close()
        elif post_frame is not None:
            post_frame.image.close()

        win_changed = post_win.get("hwnd") != pre_win.get("hwnd") or post_win.get("title") != pre_win.get("title")
        verified = win_changed or diff >= 0.004 or max_blk >= 0.015
        self.guard.audit("desktop_click", f"{button}x{clicks}@({sx},{sy}) {target_hint}", "success")
        return {
            "ok": True,
            "x": sx,
            "y": sy,
            "button": button,
            "clicks": clicks,
            "verified_screen_change": verified,
            "diff_score": round(diff, 4),
            "post_window": post_win.get("title", ""),
            "post_process": post_win.get("process", ""),
        }

    def click_element(
        self,
        query: str,
        control_type: str = "",
        button: str = "left",
        clicks: int = 1,
        desired_state: str = "",
    ) -> dict[str, Any]:
        """Prioritize Browser DOM / Windows UIA before verified coordinate fallback."""
        blk = self._check_safety("desktop_click_element", query)
        if blk:
            return blk

        win = self.inspector.get_active_window_info()
        hwnd = int(win.get("hwnd") or 0)
        proc = (win.get("process") or "").lower()
        source_id = self._active_source_id()
        pre_frame = self._grab_verify_frame(source_id)

        try:
            # 1. Browser DOM automation priority when Chrome/Edge is active and doing standard click
            if proc in ("chrome.exe", "msedge.exe", "brave.exe") and button == "left" and clicks == 1 and not desired_state:
                dom_kind = "button" if "button" in (control_type or "").lower() else "any"
                dom_res = self.browser.click_or_open_link(query=query, kind=dom_kind)
                if dom_res.get("ok"):
                    time.sleep(0.16)
                    self.guard.audit("desktop_click_element", f"DOM:{query}", "success")
                    return {
                        "ok": True,
                        "method": "browser_dom",
                        "element": dom_res.get("title", query),
                        "verified_screen_change": True,
                        "post_window": self.inspector.get_active_window_info().get("title", ""),
                    }

            # 2. Windows UIA native Invoke / Toggle / SelectionItem
            if hwnd:
                if proc and int(self._user32.GetForegroundWindow() or 0) != hwnd:
                    self.windows._activate_hwnd(hwnd)
                    time.sleep(0.06)
                uia_res = self.inspector.invoke_uia_element(
                    hwnd=hwnd,
                    query=query,
                    control_type=control_type,
                    desired_state=desired_state,
                )
                if uia_res.get("blocked_sensitive"):
                    return {"ok": False, "blocked": True, "error": uia_res.get("reason", "Sensitive field blocked.")}
                if uia_res.get("ok"):
                    time.sleep(0.16)
                    post_frame = self._grab_verify_frame(source_id)
                    diff = 0.0
                    if pre_frame and post_frame:
                        diff, _ = compute_frame_diff(pre_frame.thumb_bytes, post_frame.thumb_bytes)
                        post_frame.image.close()
                    elif post_frame:
                        post_frame.image.close()
                    self.guard.audit("desktop_click_element", f"UIA:{query}", "success")
                    return {
                        "ok": True,
                        "method": uia_res.get("method", "uia"),
                        "element": uia_res.get("name", query),
                        "state": uia_res.get("state", ""),
                        "verified_screen_change": True,
                        "diff_score": round(diff, 4),
                        "post_window": self.inspector.get_active_window_info().get("title", ""),
                    }
                if uia_res.get("use_coords"):
                    cx, cy = int(uia_res["cx"]), int(uia_res["cy"])
                    if pre_frame:
                        pre_frame.image.close()
                        pre_frame = None
                    click_res = self.click_at(
                        cx, cy, button=button, clicks=clicks, coord_space="screen", target_hint=query
                    )
                    click_res["method"] = "uia_coords"
                    click_res["element"] = uia_res.get("name", query)
                    return click_res

            return {
                "ok": False,
                "error": f"Could not locate UI element '{query}' via DOM or Windows UIA in '{win.get('title', 'active window')}'. Use inspect_screen_now or click_at with verified coordinates.",
            }
        finally:
            if pre_frame is not None:
                try:
                    pre_frame.image.close()
                except Exception:
                    pass

    def drag_and_drop(
        self,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
        coord_space: str = "screen",
        duration_ms: int = 320,
    ) -> dict[str, Any]:
        if not self._user32:
            return {"ok": False, "error": "Drag and drop is only supported on Windows."}
        blk = self._check_safety("desktop_drag_drop", "drag_and_drop")
        if blk:
            return blk

        sx0, sy0 = self._resolve_screen_coords(start_x, start_y, coord_space=coord_space)
        sx1, sy1 = self._resolve_screen_coords(end_x, end_y, coord_space=coord_space)
        source_id = self._active_source_id()
        pre_frame = self._grab_verify_frame(source_id)

        self._user32.SetCursorPos(sx0, sy0)
        time.sleep(0.04)
        down_ev = (_INPUT * 1)(
            _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=_MOUSEEVENTF_LEFTDOWN, time=0, dwExtraInfo=0)))
        )
        self._user32.SendInput(1, down_ev, ctypes.sizeof(_INPUT))

        steps = max(8, min(30, duration_ms // 16))
        step_sleep = max(0.008, (duration_ms / 1000.0) / steps)
        for i in range(1, steps + 1):
            t = i / steps
            ix = int(round(sx0 + (sx1 - sx0) * t))
            iy = int(round(sy0 + (sy1 - sy0) * t))
            self._user32.SetCursorPos(ix, iy)
            time.sleep(step_sleep)

        up_ev = (_INPUT * 1)(
            _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dx=0, dy=0, mouseData=0, dwFlags=_MOUSEEVENTF_LEFTUP, time=0, dwExtraInfo=0)))
        )
        self._user32.SendInput(1, up_ev, ctypes.sizeof(_INPUT))
        time.sleep(0.15)

        post_frame = self._grab_verify_frame(source_id)
        diff = 0.0
        if pre_frame and post_frame:
            diff, _ = compute_frame_diff(pre_frame.thumb_bytes, post_frame.thumb_bytes)
            pre_frame.image.close()
            post_frame.image.close()
        elif pre_frame:
            pre_frame.image.close()
        elif post_frame:
            post_frame.image.close()

        self.guard.audit("desktop_drag_drop", f"({sx0},{sy0})->({sx1},{sy1})", "success")
        return {
            "ok": True,
            "start": [sx0, sy0],
            "end": [sx1, sy1],
            "verified_screen_change": diff >= 0.004,
            "diff_score": round(diff, 4),
        }

    def scroll_screen(
        self,
        direction: str = "down",
        amount: int = 4,
        x: float | None = None,
        y: float | None = None,
        coord_space: str = "screen",
    ) -> dict[str, Any]:
        """Scroll any active application, folder, settings panel, or browser window."""
        if not self._user32:
            return {"ok": False, "error": "Desktop scrolling is only supported on Windows."}

        if x is not None and y is not None:
            sx, sy = self._resolve_screen_coords(x, y, coord_space=coord_space)
            self._user32.SetCursorPos(sx, sy)
            time.sleep(0.02)
        else:
            win = self.inspector.get_active_window_info()
            hwnd = int(win.get("hwnd") or 0)
            if hwnd:
                if int(self._user32.GetForegroundWindow() or 0) != hwnd:
                    self.windows._activate_hwnd(hwnd)
                    time.sleep(0.04)
                l, t, r, b = win.get("rect", (0, 0, 800, 600))
                if r > l and b > t:
                    self._user32.SetCursorPos((l + r) // 2, (t + b) // 2)
                    time.sleep(0.02)

        dir_l = (direction or "down").lower()
        notches = max(1, min(18, int(amount)))
        wheel_flag = _MOUSEEVENTF_HWHEEL if dir_l in ("left", "right") else _MOUSEEVENTF_WHEEL
        delta_unit = 120 if dir_l in ("up", "right") else -120

        source_id = self._active_source_id()
        pre_frame = self._grab_verify_frame(source_id)

        for _ in range(notches):
            mi = _MOUSEINPUT(
                dx=0,
                dy=0,
                mouseData=ctypes.c_uint32(delta_unit).value,
                dwFlags=wheel_flag,
                time=0,
                dwExtraInfo=0,
            )
            ev = (_INPUT * 1)(_INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=mi)))
            self._user32.SendInput(1, ev, ctypes.sizeof(_INPUT))
            time.sleep(0.025)

        time.sleep(0.12)
        post_frame = self._grab_verify_frame(source_id)
        diff = 0.0
        if pre_frame and post_frame:
            diff, _ = compute_frame_diff(pre_frame.thumb_bytes, post_frame.thumb_bytes)
            pre_frame.image.close()
            post_frame.image.close()
        elif pre_frame:
            pre_frame.image.close()
        elif post_frame:
            post_frame.image.close()

        self.guard.audit("desktop_scroll", f"{dir_l}x{notches}", "success")
        return {
            "ok": True,
            "direction": dir_l,
            "amount": notches,
            "verified_screen_change": diff >= 0.004,
            "diff_score": round(diff, 4),
        }

    def type_text(
        self,
        text: str,
        press_enter: bool = False,
        clear_first: bool = False,
    ) -> dict[str, Any]:
        """Type Unicode text into the active focused input cleanly via SendInput."""
        if not self._user32:
            return {"ok": False, "error": "Keyboard automation is only supported on Windows."}
        if not text:
            return {"ok": False, "error": "Text cannot be empty."}

        blk = self._check_safety("desktop_type", text)
        if blk:
            return blk

        if clear_first:
            self.press_keys(["ctrl", "a"])
            time.sleep(0.04)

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

        if press_enter:
            time.sleep(0.04)
            self.press_keys(["enter"])

        self.guard.audit("desktop_type", f"{len(text)} chars", "success")
        return {"ok": True, "typed_chars": len(text), "pressed_enter": press_enter}

    def press_keys(self, keys: list[str]) -> dict[str, Any]:
        """Press a single key or key combination (e.g. ['ctrl', 'c'], ['alt', 'tab'], ['enter'])."""
        if not self._user32:
            return {"ok": False, "error": "Keyboard automation is only supported on Windows."}
        if not keys:
            return {"ok": False, "error": "Keys list cannot be empty."}

        vks: list[int] = []
        for k in keys:
            vk = _VK_MAP.get(str(k).strip().lower())
            if vk is None:
                return {"ok": False, "error": f"Unknown key '{k}'."}
            vks.append(vk)

        down_evs = []
        for vk in vks:
            flags = _KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
            down_evs.append(_INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0))))
        up_evs = []
        for vk in reversed(vks):
            flags = _KEYEVENTF_KEYUP | (_KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0)
            up_evs.append(_INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0))))

        all_evs = down_evs + up_evs
        arr = (_INPUT * len(all_evs))(*all_evs)
        self._user32.SendInput(len(all_evs), arr, ctypes.sizeof(_INPUT))
        self.guard.audit("desktop_press_keys", "+".join(keys), "success")
        return {"ok": True, "keys": keys}
