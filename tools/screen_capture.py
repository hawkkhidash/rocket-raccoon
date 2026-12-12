"""Real-time multi-monitor & window screen capture, adaptive resizing, and visual change detection."""

from __future__ import annotations

import base64
from collections import deque
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
import os
import threading
import time
from typing import Any

from PIL import Image, ImageDraw

VISION_QUALITY_PROFILES: dict[str, dict[str, Any]] = {
    "low": {
        "label": "Low",
        "capture_interval_s": 1.40,
        "max_dim": 960,
        "jpeg_quality": 65,
        "change_threshold": 0.045,
        "localized_threshold": 0.120,
        "ai_cooldown_s": 6.0,
    },
    "balanced": {
        "label": "Balanced",
        "capture_interval_s": 0.65,
        "max_dim": 1280,
        "jpeg_quality": 78,
        "change_threshold": 0.024,
        "localized_threshold": 0.080,
        "ai_cooldown_s": 3.0,
    },
    "high": {
        "label": "High",
        "capture_interval_s": 0.30,
        "max_dim": 1600,
        "jpeg_quality": 86,
        "change_threshold": 0.015,
        "localized_threshold": 0.055,
        "ai_cooldown_s": 1.5,
    },
}

_THUMB_W = 64
_THUMB_H = 36


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


@dataclass
class CaptureSource:
    """Selectable capture target (entire desktop, single monitor, or specific window)."""

    source_id: str
    kind: str  # "desktop" | "monitor" | "window"
    label: str
    width: int
    height: int
    left: int = 0
    top: int = 0
    hwnd: int = 0
    process: str = ""
    is_primary: bool = False


@dataclass
class CapturedFrame:
    """In-memory captured frame with scaling metadata and visual change metrics."""

    frame_id: int
    timestamp: float
    source_id: str
    source_label: str
    origin_x: int
    origin_y: int
    raw_width: int
    raw_height: int
    scaled_width: int
    scaled_height: int
    dpi_scale: float
    image: Image.Image
    thumb_bytes: bytes
    dhash: int
    diff_score: float = 0.0
    max_block_diff: float = 0.0
    change_type: str = "initial"
    significant: bool = True

    def to_screen_coords(self, frame_x: float, frame_y: float) -> tuple[int, int]:
        """Convert coordinates in the scaled frame image back to physical Windows screen coordinates."""
        sx = self.raw_width / max(1, self.scaled_width)
        sy = self.raw_height / max(1, self.scaled_height)
        return (
            int(round(self.origin_x + frame_x * sx)),
            int(round(self.origin_y + frame_y * sy)),
        )


def compute_dhash(img: Image.Image) -> int:
    """Compute a 64-bit difference hash (dHash) for fast near-duplicate detection."""
    small = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = small.tobytes()
    h = 0
    bit = 0
    for y in range(8):
        row = y * 9
        for x in range(8):
            if px[row + x] > px[row + x + 1]:
                h |= 1 << bit
            bit += 1
    return h


def dhash_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def compute_frame_diff(
    prev_thumb: bytes,
    curr_thumb: bytes,
    thumb_w: int = _THUMB_W,
    thumb_h: int = _THUMB_H,
) -> tuple[float, float]:
    """Return (global_mad, max_4x4_block_mad) normalized to [0.0, 1.0]."""
    if not prev_thumb or not curr_thumb or len(prev_thumb) != len(curr_thumb):
        return 1.0, 1.0

    total_diff = 0
    n = len(curr_thumb)
    block_sums = [0] * 16
    block_counts = [0] * 16
    bw = max(1, thumb_w // 4)
    bh = max(1, thumb_h // 4)

    for idx in range(n):
        d = abs(curr_thumb[idx] - prev_thumb[idx])
        total_diff += d
        y = idx // thumb_w
        x = idx % thumb_w
        bx = min(3, x // bw)
        by = min(3, y // bh)
        b_idx = by * 4 + bx
        block_sums[b_idx] += d
        block_counts[b_idx] += 1

    global_mad = total_diff / (n * 255.0)
    max_block_mad = max(
        (block_sums[i] / (block_counts[i] * 255.0)) if block_counts[i] > 0 else 0.0
        for i in range(16)
    )
    return global_mad, max_block_mad


def get_dpi_scale_for_rect(left: int, top: int, hwnd: int = 0) -> float:
    """Query Windows per-monitor / per-window DPI scaling factor cleanly."""
    if os.name != "nt":
        return 1.0
    try:
        user32 = ctypes.windll.user32
        if hwnd and hasattr(user32, "GetDpiForWindow"):
            dpi = int(user32.GetDpiForWindow(hwnd) or 0)
            if dpi > 0:
                return max(1.0, dpi / 96.0)
        shcore = ctypes.windll.shcore
        pt = wintypes.POINT(int(left + 10), int(top + 10))
        hmon = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
        if hmon:
            dpi_x = wintypes.UINT()
            dpi_y = wintypes.UINT()
            if shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
                if dpi_x.value > 0:
                    return max(1.0, dpi_x.value / 96.0)
    except Exception:
        pass
    return 1.0


class ScreenFrameBuffer:
    """Thread-safe ring buffer holding recent in-memory frames (zero permanent disk storage)."""

    def __init__(self, maxlen: int = 6) -> None:
        self._lock = threading.RLock()
        self._frames: deque[CapturedFrame] = deque(maxlen=maxlen)

    def push(self, frame: CapturedFrame) -> None:
        with self._lock:
            self._frames.append(frame)

    def latest(self) -> CapturedFrame | None:
        with self._lock:
            return self._frames[-1] if self._frames else None

    def previous(self) -> CapturedFrame | None:
        with self._lock:
            return self._frames[-2] if len(self._frames) >= 2 else None

    def recent(self, count: int = 3) -> list[CapturedFrame]:
        with self._lock:
            return list(self._frames)[-count:]

    def clear(self) -> None:
        with self._lock:
            for f in self._frames:
                try:
                    f.image.close()
                except Exception:
                    pass
            self._frames.clear()


class ScreenCaptureManager:
    """Handles source enumeration, multi-monitor & window capture, adaptive compression, and redaction."""

    def __init__(self) -> None:
        self._frame_seq = 0
        self._seq_lock = threading.Lock()
        self._user32 = ctypes.windll.user32 if os.name == "nt" else None
        self._gdi32 = ctypes.windll.gdi32 if os.name == "nt" else None

    def _next_frame_id(self) -> int:
        with self._seq_lock:
            self._frame_seq += 1
            return self._frame_seq

    @staticmethod
    def get_quality_profile(quality: str) -> dict[str, Any]:
        return VISION_QUALITY_PROFILES.get((quality or "balanced").lower(), VISION_QUALITY_PROFILES["balanced"])

    def list_capture_sources(self, window_controller=None) -> list[CaptureSource]:
        """Enumerate all monitors, full virtual desktop, and open visible desktop windows."""
        sources: list[CaptureSource] = []
        try:
            import mss

            with mss.MSS() as sct:
                mons = sct.monitors
                if mons:
                    virt = mons[0]
                    if len(mons) > 2:
                        sources.append(
                            CaptureSource(
                                source_id="monitor:0",
                                kind="desktop",
                                label=f"All Screens — Full Desktop ({virt['width']}×{virt['height']})",
                                width=int(virt["width"]),
                                height=int(virt["height"]),
                                left=int(virt["left"]),
                                top=int(virt["top"]),
                            )
                        )
                    for idx in range(1, len(mons)):
                        m = mons[idx]
                        is_pri = bool(m.get("is_primary", idx == 1))
                        pri_tag = " [Primary]" if is_pri else ""
                        sources.append(
                            CaptureSource(
                                source_id=f"monitor:{idx}",
                                kind="monitor",
                                label=f"Screen {idx}{pri_tag} ({m['width']}×{m['height']})",
                                width=int(m["width"]),
                                height=int(m["height"]),
                                left=int(m["left"]),
                                top=int(m["top"]),
                                is_primary=is_pri,
                            )
                        )
                    if len(mons) == 2:
                        # Single monitor: also allow monitor:0 alias labeled clearly
                        pass
        except Exception:
            sources.append(
                CaptureSource(
                    source_id="monitor:1",
                    kind="monitor",
                    label="Primary Display",
                    width=1920,
                    height=1080,
                )
            )

        if window_controller is not None:
            try:
                for win in window_controller.list_open_windows(include_self=False):
                    if win.get("minimized"):
                        continue
                    hwnd = int(win["hwnd"])
                    rect = self._get_window_rect(hwnd)
                    w = max(1, rect[2] - rect[0]) if rect else 0
                    h = max(1, rect[3] - rect[1]) if rect else 0
                    if w < 80 or h < 60:
                        continue
                    title = str(win.get("title") or "Window")
                    proc = str(win.get("process") or "")
                    short_title = (title[:44] + "...") if len(title) > 47 else title
                    sources.append(
                        CaptureSource(
                            source_id=f"window:{hwnd}",
                            kind="window",
                            label=f"Window: {short_title}",
                            width=w,
                            height=h,
                            left=rect[0] if rect else 0,
                            top=rect[1] if rect else 0,
                            hwnd=hwnd,
                            process=proc,
                        )
                    )
            except Exception:
                pass
        return sources

    def _get_window_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        if not self._user32 or not hwnd or not self._user32.IsWindow(hwnd):
            return None
        rect = _RECT()
        if not self._user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)

    def _capture_window_printwindow(self, hwnd: int) -> tuple[Image.Image, int, int] | None:
        """Capture a specific window via Win32 PrintWindow (works even if partially covered)."""
        if not self._user32 or not self._gdi32 or not hwnd:
            return None
        rect = self._get_window_rect(hwnd)
        if not rect:
            return None
        left, top, right, bottom = rect
        w = right - left
        h = bottom - top
        if w <= 2 or h <= 2:
            return None

        hwnd_dc = self._user32.GetWindowDC(hwnd)
        if not hwnd_dc:
            return None
        mem_dc = self._gdi32.CreateCompatibleDC(hwnd_dc)
        bmp = self._gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
        old_obj = self._gdi32.SelectObject(mem_dc, bmp)
        try:
            # PW_RENDERFULLCONTENT = 2 (captures modern DWM/DirectComposition/Chrome/Settings)
            ok = self._user32.PrintWindow(hwnd, mem_dc, 2)
            if not ok:
                ok = self._user32.PrintWindow(hwnd, mem_dc, 0)
            if not ok:
                return None

            bmi = _BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.biWidth = w
            bmi.biHeight = -h  # top-down DIB
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0  # BI_RGB

            buf = ctypes.create_string_buffer(w * h * 4)
            lines = self._gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
            if lines <= 0:
                return None
            img = Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1).copy()
            # Reject completely black frames (some protected/GPU windows fail PrintWindow)
            extrema = img.convert("L").getextrema()
            if extrema == (0, 0):
                img.close()
                return None
            return img, left, top
        except Exception:
            return None
        finally:
            self._gdi32.SelectObject(mem_dc, old_obj)
            self._gdi32.DeleteObject(bmp)
            self._gdi32.DeleteDC(mem_dc)
            self._user32.ReleaseDC(hwnd, hwnd_dc)

    def _grab_raw_pil(
        self,
        source_id: str,
        window_controller=None,
    ) -> tuple[Image.Image, int, int, str, int]:
        """Return (raw_rgb_image, origin_x, origin_y, resolved_label, hwnd)."""
        sid = (source_id or "monitor:1").strip()

        if sid.startswith("window:"):
            try:
                hwnd = int(sid.split(":", 1)[1])
            except ValueError as exc:
                raise RuntimeError(f"Invalid window capture source '{sid}'.") from exc
            if not self._user32 or not self._user32.IsWindow(hwnd):
                raise RuntimeError("The shared window was closed.")
            if self._user32.IsIconic(hwnd):
                raise RuntimeError("The shared window is minimized.")
            title = window_controller._get_window_title(hwnd) if window_controller else f"Window {hwnd}"
            pw = self._capture_window_printwindow(hwnd)
            if pw is not None:
                img, ox, oy = pw
                return img, ox, oy, f"Window: {title[:42]}", hwnd
            rect = self._get_window_rect(hwnd)
            if not rect:
                raise RuntimeError("Could not read shared window bounds.")
            left, top, right, bottom = rect
            import mss

            with mss.MSS() as sct:
                region = {"left": left, "top": top, "width": max(1, right - left), "height": max(1, bottom - top)}
                shot = sct.grab(region)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                return img, left, top, f"Window: {title[:42]}", hwnd

        # Monitor or entire virtual desktop
        mon_idx = 1
        if sid.startswith("monitor:"):
            try:
                mon_idx = int(sid.split(":", 1)[1])
            except ValueError:
                mon_idx = 1

        try:
            import mss

            with mss.MSS() as sct:
                mons = sct.monitors
                if not mons:
                    raise RuntimeError("No display monitors detected.")
                if mon_idx < 0 or mon_idx >= len(mons):
                    mon_idx = 1 if len(mons) > 1 else 0
                mon = mons[mon_idx]
                shot = sct.grab(mon)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                label = (
                    f"All Screens ({shot.width}×{shot.height})"
                    if mon_idx == 0 and len(mons) > 2
                    else f"Screen {max(1, mon_idx)} ({shot.width}×{shot.height})"
                )
                return img, int(mon["left"]), int(mon["top"]), label, 0
        except Exception as exc:
            # Fallback to PIL ImageGrab (primary screen or all_screens)
            from PIL import ImageGrab

            all_scr = mon_idx == 0
            img = ImageGrab.grab(all_screens=all_scr)
            if img.mode != "RGB":
                img = img.convert("RGB")
            label = f"Desktop ({img.width}×{img.height})"
            return img, 0, 0, label, 0

    def capture_thumbnail_png(self, source_id: str, max_w: int = 220, max_h: int = 128, window_controller=None) -> bytes | None:
        """Capture a lightweight PNG thumbnail for the permission/source picker dialog."""
        try:
            img, _, _, _, _ = self._grab_raw_pil(source_id, window_controller=window_controller)
            try:
                img.thumbnail((max_w, max_h), Image.Resampling.BILINEAR)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                return buf.getvalue()
            finally:
                img.close()
        except Exception:
            return None

    def grab_frame(
        self,
        source_id: str,
        quality: str = "balanced",
        prev_frame: CapturedFrame | None = None,
        window_controller=None,
    ) -> CapturedFrame:
        """Capture a frame, resize for AI efficiency, and compute change-detection metrics."""
        prof = self.get_quality_profile(quality)
        raw_img, origin_x, origin_y, label, hwnd = self._grab_raw_pil(
            source_id, window_controller=window_controller
        )
        raw_w, raw_h = raw_img.size
        max_dim = int(prof["max_dim"])
        if max(raw_w, raw_h) > max_dim:
            resample = Image.Resampling.LANCZOS if quality == "high" else Image.Resampling.BILINEAR
            raw_img.thumbnail((max_dim, max_dim), resample)
        scaled_w, scaled_h = raw_img.size

        thumb = raw_img.convert("L").resize((_THUMB_W, _THUMB_H), Image.Resampling.BILINEAR)
        thumb_bytes = thumb.tobytes()
        thumb.close()
        dhash = compute_dhash(raw_img)

        diff_score = 0.0
        max_block_diff = 0.0
        change_type = "initial"
        significant = True

        if prev_frame is not None:
            if (prev_frame.raw_width, prev_frame.raw_height) != (raw_w, raw_h) or prev_frame.source_id != source_id:
                diff_score = 1.0
                max_block_diff = 1.0
                change_type = "resolution_change"
                significant = True
            else:
                diff_score, max_block_diff = compute_frame_diff(prev_frame.thumb_bytes, thumb_bytes)
                hdist = dhash_distance(prev_frame.dhash, dhash)
                g_thr = float(prof["change_threshold"])
                b_thr = float(prof["localized_threshold"])

                if diff_score >= max(0.16, g_thr * 5.0) or hdist >= 16:
                    change_type = "scene_change"
                    significant = True
                elif max_block_diff >= b_thr and diff_score < g_thr * 2.5:
                    change_type = "popup_or_region"
                    significant = True
                elif diff_score >= g_thr or hdist >= 5:
                    change_type = "content_update"
                    significant = True
                else:
                    change_type = "steady"
                    significant = False

        dpi_scale = get_dpi_scale_for_rect(origin_x, origin_y, hwnd=hwnd)
        return CapturedFrame(
            frame_id=self._next_frame_id(),
            timestamp=time.monotonic(),
            source_id=source_id,
            source_label=label,
            origin_x=origin_x,
            origin_y=origin_y,
            raw_width=raw_w,
            raw_height=raw_h,
            scaled_width=scaled_w,
            scaled_height=scaled_h,
            dpi_scale=dpi_scale,
            image=raw_img,
            thumb_bytes=thumb_bytes,
            dhash=dhash,
            diff_score=diff_score,
            max_block_diff=max_block_diff,
            change_type=change_type,
            significant=significant,
        )

    @staticmethod
    def apply_privacy_masks(
        frame: CapturedFrame,
        sensitive_rects: list[tuple[int, int, int, int]],
    ) -> Image.Image:
        """Return a copy of frame.image with sensitive screen regions (e.g. password inputs) masked out."""
        if not sensitive_rects:
            return frame.image
        sx = frame.scaled_width / max(1, frame.raw_width)
        sy = frame.scaled_height / max(1, frame.raw_height)
        masked = frame.image.copy()
        draw = ImageDraw.Draw(masked)
        for left, top, right, bottom in sensitive_rects:
            x0 = max(0, int((left - frame.origin_x) * sx) - 2)
            y0 = max(0, int((top - frame.origin_y) * sy) - 2)
            x1 = min(frame.scaled_width, int((right - frame.origin_x) * sx) + 2)
            y1 = min(frame.scaled_height, int((bottom - frame.origin_y) * sy) + 2)
            if x1 > x0 and y1 > y0:
                draw.rectangle([x0, y0, x1, y1], fill=(12, 14, 22), outline=(255, 60, 80), width=2)
                if (x1 - x0) >= 60 and (y1 - y0) >= 16:
                    draw.text((x0 + 6, y0 + 2), "[REDACTED]", fill=(255, 110, 120))
        return masked

    @staticmethod
    def encode_image_for_vision(
        image: Image.Image,
        jpeg_quality: int = 78,
        max_dim: int | None = None,
    ) -> str:
        """Encode an in-memory PIL image as a base64 JPEG data URI without touching disk."""
        work = image
        copied = False
        if max_dim and max(work.width, work.height) > max_dim:
            work = work.copy()
            copied = True
            work.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
        if work.mode != "RGB":
            conv = work.convert("RGB")
            if copied:
                work.close()
            work = conv
            copied = True
        try:
            buf = io.BytesIO()
            work.save(buf, format="JPEG", quality=int(jpeg_quality), optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"
        finally:
            if copied:
                work.close()
