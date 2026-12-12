"""Hybrid screen understanding: Windows WinRT OCR, UI Automation (UIA) tree, Browser DOM, and privacy masking."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import io
import json
import os
import re
import subprocess
import threading
import time
from typing import Any

from PIL import Image

# UI Automation ControlType & Pattern IDs (Windows UIAutomationCore.dll)
_UIA_NAME_PROP_ID = 30005
_UIA_CONTROL_TYPE_PROP_ID = 30003
_UIA_IS_PASSWORD_PROP_ID = 30019

_UIA_CONTROL_TYPES: dict[int, str] = {
    50000: "Button",
    50002: "CheckBox",
    50003: "ComboBox",
    50004: "Edit",
    50005: "Hyperlink",
    50007: "ListItem",
    50011: "MenuItem",
    50013: "RadioButton",
    50019: "TabItem",
    50020: "Text",
    50023: "TreeItem",
    50025: "Window",
    50026: "Pane",
    50030: "Document",
}

_UIA_INVOKE_PATTERN_ID = 10000
_UIA_SELECTION_ITEM_PATTERN_ID = 10010
_UIA_VALUE_PATTERN_ID = 10002
_UIA_TOGGLE_PATTERN_ID = 10015
_TREE_SCOPE_DESCENDANTS = 4

_SENSITIVE_WINDOW_PROCESSES = {
    "credentialuibroker.exe",
    "1password.exe",
    "bitwarden.exe",
    "keepass.exe",
    "keepassxc.exe",
    "lastpass.exe",
    "dashlane.exe",
}

_SENSITIVE_TITLE_KEYWORDS = (
    "password",
    "passkey",
    "credential",
    "windows security",
    "enter pin",
    "1password",
    "bitwarden",
    "keepass",
    "private key",
    "seed phrase",
    "credit card",
)

_SECRET_TEXT_PATTERNS = (
    re.compile(r"(sk-[A-Za-z0-9_\-]{12,})"),
    re.compile(r"(gsk_[A-Za-z0-9_\-]{12,})"),
    re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"),
    re.compile(r"(ghp_[A-Za-z0-9]{20,})"),
    re.compile(r"((?:password|passwd|secret|api[_\s]?key)\s*[:=]\s*)\S+", re.IGNORECASE),
)

_PS_WINRT_OCR_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataWriter, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*' })[0]
function Await($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$ocr = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $ocr) {
    $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
    if ($langs.Count -gt 0) {
        $ocr = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0])
    }
}
Write-Output "READY"
[Console]::Out.Flush()
while ($null -ne ($line = [Console]::In.ReadLine())) {
    if ($line -eq "EXIT") { break }
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    if ($null -eq $ocr) {
        @{ ok = $false; error = "No Windows OCR language pack available." } | ConvertTo-Json -Compress
        [Console]::Out.Flush()
        continue
    }
    try {
        $bytes = [Convert]::FromBase64String($line)
        $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
        $writer = New-Object Windows.Storage.Streams.DataWriter($stream)
        $writer.WriteBytes($bytes)
        $storeOp = $writer.StoreAsync()
        while ($storeOp.Status -eq "Started") { Start-Sleep -Milliseconds 1 }
        $writer.DetachStream() | Out-Null
        $stream.Seek(0)
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($ocr.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        $lines = @()
        foreach ($l in $res.Lines) {
            $words = @()
            foreach ($w in $l.Words) {
                $r = $w.BoundingRect
                $words += @{ text = $w.Text; x = [int]$r.X; y = [int]$r.Y; w = [int]$r.Width; h = [int]$r.Height }
            }
            $lines += @{ text = $l.Text; words = $words }
        }
        @{ ok = $true; text = $res.Text; lines = $lines } | ConvertTo-Json -Compress -Depth 4
        [Console]::Out.Flush()
        $bmp.Dispose()
        $stream.Dispose()
    } catch {
        @{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress
        [Console]::Out.Flush()
    }
}
"""


def redact_sensitive_text(text: str) -> str:
    """Mask API keys and inline password assignments before storing or sending OCR text."""
    out = text or ""
    for pat in _SECRET_TEXT_PATTERNS:
        if pat.groups >= 1 and "password" in pat.pattern.lower():
            out = pat.sub(r"\1***REDACTED***", out)
        else:
            out = pat.sub("***REDACTED***", out)
    return out


class WindowsOcrWorker:
    """Persistent lazy-started Windows WinRT OCR worker for fast local text & bounding-box extraction."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._available = os.name == "nt"
        self._failed_once = False

    def _ensure_started(self) -> subprocess.Popen[str] | None:
        if not self._available or self._failed_once:
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        try:
            enc = base64.b64encode(_PS_WINRT_OCR_SCRIPT.encode("utf-16le")).decode("ascii")
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creation_flags,
            )
            ready = proc.stdout.readline().strip() if proc.stdout else ""
            if ready != "READY":
                proc.kill()
                self._failed_once = True
                return None
            self._proc = proc
            return proc
        except Exception:
            self._failed_once = True
            return None

    def recognize_image(self, image: Image.Image, redact: bool = True) -> dict[str, Any]:
        """Run Windows OCR on an in-memory PIL image and return text + word boxes."""
        if not self._available:
            return {"ok": False, "text": "", "lines": [], "error": "WinRT OCR only available on Windows."}

        buf = io.BytesIO()
        work = image.convert("RGB") if image.mode != "RGB" else image
        try:
            work.save(buf, format="PNG")
        finally:
            if work is not image:
                work.close()
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        with self._lock:
            proc = self._ensure_started()
            if proc is None or proc.stdin is None or proc.stdout is None:
                return {"ok": False, "text": "", "lines": [], "error": "OCR worker unavailable."}
            try:
                proc.stdin.write(b64 + "\n")
                proc.stdin.flush()
                raw_line = proc.stdout.readline()
                if not raw_line:
                    self._restart_unlocked()
                    return {"ok": False, "text": "", "lines": [], "error": "OCR worker returned empty output."}
                payload = json.loads(raw_line)
                if payload.get("ok") and redact:
                    payload["text"] = redact_sensitive_text(str(payload.get("text") or ""))
                return payload
            except Exception as exc:
                self._restart_unlocked()
                return {"ok": False, "text": "", "lines": [], "error": str(exc)}

    def _close_proc_pipes(self, proc: subprocess.Popen[str]) -> None:
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except Exception:
                    pass

    def _restart_unlocked(self) -> None:
        if self._proc is not None:
            try:
                self._proc.kill()
                self._proc.wait(timeout=1.0)
            except Exception:
                pass
            self._close_proc_pipes(self._proc)
            self._proc = None

    def close(self) -> None:
        with self._lock:
            if self._proc is not None:
                try:
                    if self._proc.stdin and self._proc.poll() is None:
                        self._proc.stdin.write("EXIT\n")
                        self._proc.stdin.flush()
                    self._proc.wait(timeout=1.5)
                except Exception:
                    try:
                        self._proc.kill()
                        self._proc.wait(timeout=1.0)
                    except Exception:
                        pass
                finally:
                    self._close_proc_pipes(self._proc)
                    self._proc = None


@dataclass
class UIElementInfo:
    """Normalized UI element from Windows UIA or Browser DOM with screen coordinates."""

    index: int
    source: str  # "uia" | "dom"
    control_type: str
    name: str
    left: int
    top: int
    right: int
    bottom: int
    cx: int
    cy: int
    enabled: bool = True
    is_password: bool = False
    toggle_state: str = ""  # "", "on", "off", "indeterminate"
    value: str = ""
    automation_id: str = ""
    href: str = ""


@dataclass
class ScreenContextSnapshot:
    """Lightweight multimodal screen representation combining window, UIA, DOM, OCR, and change state."""

    timestamp: float
    frame_id: int
    source_id: str
    source_label: str
    active_hwnd: int = 0
    active_app: str = ""
    active_title: str = ""
    active_class: str = ""
    is_dialog: bool = False
    is_sensitive_window: bool = False
    sensitive_rects: list[tuple[int, int, int, int]] = field(default_factory=list)
    elements: list[UIElementInfo] = field(default_factory=list)
    ocr_text: str = ""
    browser_url: str = ""
    browser_title: str = ""
    browser_alerts: list[str] = field(default_factory=list)
    change_type: str = "initial"
    diff_score: float = 0.0
    ai_summary: str = ""
    raw_width: int = 0
    raw_height: int = 0
    dpi_scale: float = 1.0

    def format_for_llm(self, max_elements: int = 35, max_ocr_chars: int = 1200) -> str:
        """Render concise structured context for vision/reasoning LLM prompts."""
        lines = [
            f"Shared Source: {self.source_label} ({self.raw_width}x{self.raw_height}, DPI {self.dpi_scale:.2f}x)",
            f"Active Window: {self.active_title or 'Unknown'} (Process: {self.active_app or 'Unknown'}, HWND: {self.active_hwnd})",
            f"Screen Change: {self.change_type} (diff={self.diff_score:.3f})",
        ]
        if self.is_dialog:
            lines.append("Notice: Active window appears to be a dialog/popup.")
        if self.is_sensitive_window or self.sensitive_rects:
            lines.append("Privacy Guard: Sensitive/password region detected and masked from image.")
        if self.browser_url:
            lines.append(f"Browser Tab: {self.browser_title} | URL: {self.browser_url}")
        if self.browser_alerts:
            lines.append("Browser Alerts/Errors: " + " | ".join(self.browser_alerts[:4]))

        if self.elements:
            lines.append("Detected Interactive/Text Elements (exact screen coordinates):")
            for el in self.elements[:max_elements]:
                parts = [f"  [{el.index}] {el.source.upper()} {el.control_type}"]
                if el.name:
                    parts.append(f'"{el.name[:65]}"')
                parts.append(f"@({el.cx},{el.cy})")
                if el.toggle_state:
                    parts.append(f"[toggle={el.toggle_state}]")
                if el.value and not el.is_password:
                    parts.append(f"[val={el.value[:40]}]")
                if not el.enabled:
                    parts.append("[disabled]")
                lines.append(" ".join(parts))

        if self.ocr_text.strip():
            snippet = self.ocr_text.strip()[:max_ocr_chars]
            lines.append(f"OCR Screen Text:\n{snippet}")

        return "\n".join(lines)


class ScreenInspector:
    """Combines Win32 foreground info, Windows UIA, Browser CDP DOM, and WinRT OCR."""

    def __init__(self, window_controller, cdp_bridge=None) -> None:
        self.windows = window_controller
        self.cdp = cdp_bridge
        self.ocr = WindowsOcrWorker()
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None

    def get_active_window_info(self, preferred_hwnd: int = 0) -> dict[str, Any]:
        """Return metadata for target HWND or active external foreground window."""
        if not self._user32:
            return {"hwnd": 0, "title": "", "process": "", "class": "", "rect": (0, 0, 0, 0)}

        hwnd = int(preferred_hwnd or 0)
        if not hwnd or not self._user32.IsWindow(hwnd):
            fg = int(self._user32.GetForegroundWindow() or 0)
            self_hwnd = getattr(self.windows, "_self_hwnd", 0)
            if fg and fg != self_hwnd and self.windows._is_user_window(fg):
                hwnd = fg
            else:
                last_ext = getattr(self.windows, "_last_external_hwnd", 0)
                if last_ext and self._user32.IsWindow(last_ext) and not self._user32.IsIconic(last_ext):
                    hwnd = last_ext
                else:
                    wins = self.windows.list_open_windows(include_self=False)
                    non_min = [w for w in wins if not w.get("minimized")]
                    hwnd = int(non_min[0]["hwnd"]) if non_min else (int(wins[0]["hwnd"]) if wins else fg)

        if not hwnd:
            return {"hwnd": 0, "title": "", "process": "", "class": "", "rect": (0, 0, 0, 0)}

        title = self.windows._get_window_title(hwnd)
        cls = self.windows._get_window_class(hwnd)
        _, proc = self.windows._get_window_process_name(hwnd)

        class _RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        r = _RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(r))
        return {
            "hwnd": hwnd,
            "title": title,
            "process": proc,
            "class": cls,
            "rect": (int(r.left), int(r.top), int(r.right), int(r.bottom)),
        }

    @staticmethod
    def is_window_sensitive(title: str, process: str) -> bool:
        p = (process or "").strip().lower()
        t = (title or "").strip().lower()
        if p in _SENSITIVE_WINDOW_PROCESSES:
            return True
        return any(k in t for k in _SENSITIVE_TITLE_KEYWORDS)

    def inspect_uia_elements(
        self,
        hwnd: int,
        max_elements: int = 55,
        time_budget_s: float = 0.22,
    ) -> tuple[list[UIElementInfo], list[tuple[int, int, int, int]]]:
        """Walk visible UIA controls & static text in hwnd within a strict time budget."""
        if os.name != "nt" or not hwnd:
            return [], []

        elements: list[UIElementInfo] = []
        sensitive_rects: list[tuple[int, int, int, int]] = []
        com_inited = False
        deadline = time.monotonic() + time_budget_s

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
            root = uia.ElementFromHandle(hwnd)
            if not root:
                return [], []

            cond = uia.CreateTrueCondition()
            found = root.FindAll(_TREE_SCOPE_DESCENDANTS, cond)
            total = min(int(found.Length) if found else 0, 220)
            seen: set[str] = set()

            for i in range(total):
                if time.monotonic() > deadline or len(elements) >= max_elements:
                    break
                node = found.GetElement(i)
                try:
                    if bool(node.CurrentIsOffscreen):
                        continue
                    ct_id = int(node.CurrentControlType)
                    ct_name = _UIA_CONTROL_TYPES.get(ct_id, "")
                    if not ct_name:
                        continue
                    br = node.CurrentBoundingRectangle
                    w = int(br.right - br.left)
                    h = int(br.bottom - br.top)
                    if w <= 4 or h <= 4 or w > 4000 or h > 3000:
                        continue

                    is_pw = False
                    try:
                        is_pw = bool(node.CurrentIsPassword)
                    except Exception:
                        is_pw = False

                    if is_pw:
                        sensitive_rects.append((int(br.left), int(br.top), int(br.right), int(br.bottom)))

                    name = " ".join((node.CurrentName or "").split()).strip()
                    auto_id = ""
                    try:
                        auto_id = str(node.CurrentAutomationId or "").strip()
                    except Exception:
                        pass

                    # Check toggle state (e.g. Dark Mode switch, checkboxes)
                    toggle_state = ""
                    if ct_id in (50000, 50002, 50013, 50026):
                        try:
                            t_pat = node.GetCurrentPattern(_UIA_TOGGLE_PATTERN_ID)
                            if t_pat:
                                tp = t_pat.QueryInterface(uia_mod.IUIAutomationTogglePattern)
                                st_val = int(tp.CurrentToggleState)
                                toggle_state = {0: "off", 1: "on", 2: "indeterminate"}.get(st_val, "")
                        except Exception:
                            pass

                    # Read value for edits/comboboxes only when NOT password
                    val_str = ""
                    if not is_pw and ct_id in (50003, 50004):
                        try:
                            v_pat = node.GetCurrentPattern(_UIA_VALUE_PATTERN_ID)
                            if v_pat:
                                vp = v_pat.QueryInterface(uia_mod.IUIAutomationValuePattern)
                                raw_v = str(vp.CurrentValue or "").strip()
                                val_str = redact_sensitive_text(raw_v[:80])
                        except Exception:
                            pass

                    if not name and not val_str and not is_pw and not toggle_state:
                        continue
                    if is_pw and not name:
                        name = "Password Field"
                    if ct_name == "Text" and len(name) < 2:
                        continue

                    sig = f"{ct_name}|{name[:45]}|{int(br.left)//6}|{int(br.top)//6}"
                    if sig in seen:
                        continue
                    seen.add(sig)

                    elements.append(
                        UIElementInfo(
                            index=len(elements) + 1,
                            source="uia",
                            control_type=ct_name,
                            name=redact_sensitive_text(name[:100]) if name else "",
                            left=int(br.left),
                            top=int(br.top),
                            right=int(br.right),
                            bottom=int(br.bottom),
                            cx=int((br.left + br.right) / 2),
                            cy=int((br.top + br.bottom) / 2),
                            enabled=bool(node.CurrentIsEnabled),
                            is_password=is_pw,
                            toggle_state=toggle_state,
                            value=val_str,
                            automation_id=auto_id[:60],
                        )
                    )
                except Exception:
                    continue

            return elements, sensitive_rects
        except Exception:
            return [], []
        finally:
            if com_inited:
                try:
                    import comtypes

                    comtypes.CoUninitialize()
                except Exception:
                    pass

    def inspect_browser_dom(self, hwnd: int, start_index: int = 1) -> dict[str, Any]:
        """Extract visible DOM buttons/links/alerts and screen-mapped coords via CDP when available."""
        if not self.cdp:
            return {}
        try:
            tabs = self.cdp.get_tab_registry()
        except Exception:
            return {}
        if not tabs:
            return {}
        active = next((t for t in tabs if t.get("active")), tabs[0])
        ws_url = active.get("ws_url", "")
        if not ws_url:
            return {"url": active.get("url", ""), "title": active.get("title", ""), "elements": [], "alerts": []}

        js = r"""(() => {
            const chromeTop = (window.outerHeight && window.innerHeight)
                ? Math.max(0, window.outerHeight - window.innerHeight) : 88;
            const baseX = (window.screenX || 0);
            const baseY = (window.screenY || 0) + chromeTop;
            const dpr = window.devicePixelRatio || 1;
            const isVis = (el) => {
                if (!el) return false;
                const r = el.getBoundingClientRect();
                const st = getComputedStyle(el);
                return r.width > 12 && r.height > 10 && r.bottom > 0 && r.top < window.innerHeight
                    && st.visibility !== 'hidden' && st.display !== 'none';
            };
            const alerts = [];
            for (const al of document.querySelectorAll('[role="alert"], .error, .alert, .toast')) {
                if (isVis(al)) {
                    const t = (al.innerText || '').replace(/\s+/g, ' ').trim();
                    if (t) alerts.push(t.slice(0, 140));
                }
            }
            const items = [];
            const seen = new Set();
            const sel = 'button, a[href], input, textarea, select, [role="button"], [role="link"], [role="switch"]';
            for (const el of document.querySelectorAll(sel)) {
                if (!isVis(el) || items.length >= 30) continue;
                const r = el.getBoundingClientRect();
                const isPw = (el.type || '').toLowerCase() === 'password';
                const label = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('title') || el.value || '').replace(/\s+/g, ' ').trim();
                if (!label && !isPw) continue;
                const key = label.slice(0, 40) + '|' + Math.round(r.left) + '|' + Math.round(r.top);
                if (seen.has(key)) continue;
                seen.add(key);
                const sx = Math.round((baseX + r.left) * dpr);
                const sy = Math.round((baseY + r.top) * dpr);
                const sw = Math.round(r.width * dpr);
                const sh = Math.round(r.height * dpr);
                items.push({
                    tag: (el.tagName || '').toLowerCase(),
                    type: isPw ? 'Password' : (el.getAttribute('role') || el.tagName || 'Element'),
                    name: isPw ? 'Password Field' : label.slice(0, 90),
                    left: sx, top: sy, right: sx + sw, bottom: sy + sh,
                    cx: Math.round(sx + sw / 2), cy: Math.round(sy + sh / 2),
                    is_password: isPw,
                    href: el.href || ''
                });
            }
            return { url: location.href, title: document.title, alerts: alerts.slice(0, 5), items };
        })()"""
        try:
            data = self.cdp._eval_js(ws_url, js, timeout=0.9) or {}
        except Exception:
            return {"url": active.get("url", ""), "title": active.get("title", ""), "elements": [], "alerts": []}

        dom_elements: list[UIElementInfo] = []
        pw_rects: list[tuple[int, int, int, int]] = []
        idx = start_index
        for it in data.get("items") or []:
            is_pw = bool(it.get("is_password"))
            rect = (int(it["left"]), int(it["top"]), int(it["right"]), int(it["bottom"]))
            if is_pw:
                pw_rects.append(rect)
            dom_elements.append(
                UIElementInfo(
                    index=idx,
                    source="dom",
                    control_type=str(it.get("type") or "Element"),
                    name=redact_sensitive_text(str(it.get("name") or "")),
                    left=rect[0],
                    top=rect[1],
                    right=rect[2],
                    bottom=rect[3],
                    cx=int(it["cx"]),
                    cy=int(it["cy"]),
                    is_password=is_pw,
                    href=str(it.get("href") or ""),
                )
            )
            idx += 1

        return {
            "url": str(data.get("url") or active.get("url") or ""),
            "title": str(data.get("title") or active.get("title") or ""),
            "alerts": [redact_sensitive_text(str(a)) for a in (data.get("alerts") or [])],
            "elements": dom_elements,
            "sensitive_rects": pw_rects,
        }

    def build_snapshot(
        self,
        frame,
        run_ocr: bool = True,
        redact: bool = True,
    ) -> ScreenContextSnapshot:
        """Build a unified ScreenContextSnapshot from frame + foreground window + UIA + DOM + OCR."""
        target_hwnd = 0
        if frame.source_id.startswith("window:"):
            try:
                target_hwnd = int(frame.source_id.split(":", 1)[1])
            except ValueError:
                target_hwnd = 0

        win_info = self.get_active_window_info(preferred_hwnd=target_hwnd)
        hwnd = int(win_info.get("hwnd") or 0)
        title = str(win_info.get("title") or "")
        proc = str(win_info.get("process") or "")
        cls = str(win_info.get("class") or "")
        is_dialog = cls == "#32770" or any(w in title.lower() for w in ("error", "warning", "alert", "confirm"))
        is_sensitive = self.is_window_sensitive(title, proc)

        uia_elems, pw_rects = self.inspect_uia_elements(hwnd) if hwnd else ([], [])
        elements = list(uia_elems)
        sensitive_rects = list(pw_rects)

        browser_url = ""
        browser_title = ""
        browser_alerts: list[str] = []
        if proc.lower() in ("chrome.exe", "msedge.exe", "brave.exe"):
            dom = self.inspect_browser_dom(hwnd, start_index=len(elements) + 1)
            if dom:
                browser_url = dom.get("url", "")
                browser_title = dom.get("title", "")
                browser_alerts = dom.get("alerts", [])
                elements.extend(dom.get("elements") or [])
                sensitive_rects.extend(dom.get("sensitive_rects") or [])

        ocr_text = ""
        if run_ocr and not is_sensitive:
            ocr_res = self.ocr.recognize_image(frame.image, redact=redact)
            if ocr_res.get("ok"):
                ocr_text = str(ocr_res.get("text") or "")

        return ScreenContextSnapshot(
            timestamp=frame.timestamp,
            frame_id=frame.frame_id,
            source_id=frame.source_id,
            source_label=frame.source_label,
            active_hwnd=hwnd,
            active_app=proc,
            active_title=title,
            active_class=cls,
            is_dialog=is_dialog,
            is_sensitive_window=is_sensitive,
            sensitive_rects=sensitive_rects,
            elements=elements,
            ocr_text=ocr_text,
            browser_url=browser_url,
            browser_title=browser_title,
            browser_alerts=browser_alerts,
            change_type=frame.change_type,
            diff_score=frame.diff_score,
            raw_width=frame.raw_width,
            raw_height=frame.raw_height,
            dpi_scale=frame.dpi_scale,
        )

    def invoke_uia_element(
        self,
        hwnd: int,
        query: str,
        control_type: str = "",
        desired_state: str = "",
    ) -> dict[str, Any]:
        """Try native UIA InvokePattern / TogglePattern / SelectionItemPattern before coordinate fallback."""
        if os.name != "nt" or not hwnd or not query.strip():
            return {"ok": False, "reason": "UIA unavailable"}

        needle = query.strip().lower()
        ct_filter = control_type.strip().lower()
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
            root = uia.ElementFromHandle(hwnd)
            if not root:
                return {"ok": False, "reason": "ElementFromHandle failed"}

            found = root.FindAll(_TREE_SCOPE_DESCENDANTS, uia.CreateTrueCondition())
            total = min(int(found.Length) if found else 0, 260)
            best_node = None
            best_score = 0
            best_meta: dict[str, Any] = {}

            for i in range(total):
                node = found.GetElement(i)
                try:
                    if bool(node.CurrentIsOffscreen):
                        continue
                    ct_id = int(node.CurrentControlType)
                    ct_name = _UIA_CONTROL_TYPES.get(ct_id, "")
                    if ct_filter and ct_filter not in ct_name.lower():
                        continue
                    name = " ".join((node.CurrentName or "").split()).strip()
                    auto_id = str(node.CurrentAutomationId or "").strip()
                    hay = f"{name} {auto_id}".lower().strip()
                    if not hay:
                        continue
                    score = 0
                    if name.lower() == needle:
                        score = 200
                    elif needle in hay:
                        score = 120
                    else:
                        words = [w for w in needle.split() if len(w) >= 2]
                        hits = sum(1 for w in words if w in hay)
                        if hits:
                            score = hits * 30
                    if score > best_score:
                        br = node.CurrentBoundingRectangle
                        if (br.right - br.left) <= 2 or (br.bottom - br.top) <= 2:
                            continue
                        best_score = score
                        best_node = node
                        best_meta = {
                            "name": name or auto_id,
                            "control_type": ct_name,
                            "cx": int((br.left + br.right) / 2),
                            "cy": int((br.top + br.bottom) / 2),
                            "is_password": bool(getattr(node, "CurrentIsPassword", False)),
                        }
                except Exception:
                    continue

            if best_node is None or best_score < 30:
                return {"ok": False, "reason": f"No UIA element matching '{query}'"}

            if best_meta.get("is_password"):
                return {"ok": False, "blocked_sensitive": True, "reason": "Refusing automated interaction with password field."}

            # 1. Try TogglePattern if desired_state given or checkbox/switch
            try:
                t_pat = best_node.GetCurrentPattern(_UIA_TOGGLE_PATTERN_ID)
                if t_pat:
                    tp = t_pat.QueryInterface(uia_mod.IUIAutomationTogglePattern)
                    cur_state = {0: "off", 1: "on", 2: "indeterminate"}.get(int(tp.CurrentToggleState), "")
                    want = desired_state.strip().lower()
                    if want in ("on", "off") and cur_state == want:
                        return {"ok": True, "method": "uia_toggle_already", "state": cur_state, **best_meta}
                    tp.Toggle()
                    time.sleep(0.08)
                    new_state = {0: "off", 1: "on", 2: "indeterminate"}.get(int(tp.CurrentToggleState), "")
                    return {"ok": True, "method": "uia_toggle", "state": new_state, **best_meta}
            except Exception:
                pass

            # 2. Try InvokePattern
            try:
                i_pat = best_node.GetCurrentPattern(_UIA_INVOKE_PATTERN_ID)
                if i_pat:
                    ip = i_pat.QueryInterface(uia_mod.IUIAutomationInvokePattern)
                    ip.Invoke()
                    return {"ok": True, "method": "uia_invoke", **best_meta}
            except Exception:
                pass

            # 3. Try SelectionItemPattern
            try:
                s_pat = best_node.GetCurrentPattern(_UIA_SELECTION_ITEM_PATTERN_ID)
                if s_pat:
                    sp = s_pat.QueryInterface(uia_mod.IUIAutomationSelectionItemPattern)
                    sp.Select()
                    return {"ok": True, "method": "uia_select", **best_meta}
            except Exception:
                pass

            # 4. Return verified UIA bounding coordinates so desktop controller clicks accurately
            return {"ok": False, "use_coords": True, **best_meta}
        except Exception as exc:
            return {"ok": False, "reason": str(exc)}
        finally:
            if com_inited:
                try:
                    import comtypes

                    comtypes.CoUninitialize()
                except Exception:
                    pass

    def close(self) -> None:
        self.ocr.close()
