"""On-demand screenshot capture with explicit user authorization and vision prep."""

from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from tools.permissions import ConfirmationRequest, PermissionGuard


class ScreenshotTool:
    """Captures screenshots only on explicit user request (never runs continuously)."""

    def __init__(self, guard: PermissionGuard, screenshots_dir: Path) -> None:
        self.guard = guard
        self.screenshots_dir = screenshots_dir
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)

    def capture(self, bypass_confirm: bool = False) -> dict[str, Any]:
        """Capture the primary screen after authorization and return file path + info."""
        if not bypass_confirm:
            req = ConfirmationRequest(
                action="capture_screenshot",
                title="Capture Screen",
                summary="Rocket wants to take a one-time screenshot of your current display.",
                details=[
                    f"Save folder: {self.screenshots_dir}",
                    "No background recording is active.",
                ],
                risk_level="low",
            )
            if not self.guard.request_confirmation(
                req, setting_flag=self.guard.config.settings.confirm_screenshot
            ):
                return {"ok": False, "cancelled": True, "error": "Screenshot cancelled by user."}

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = self.screenshots_dir / f"rocket_screen_{ts}.png"

        try:
            import mss

            with mss.MSS() as sct:
                monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                shot = sct.grab(monitor)
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                img.save(out_path, format="PNG")
        except Exception as exc:
            # Fallback to PIL ImageGrab
            try:
                from PIL import ImageGrab

                img = ImageGrab.grab()
                img.save(out_path, format="PNG")
            except Exception as exc2:
                self.guard.audit("capture_screenshot", str(out_path), "failed", f"{exc}; {exc2}")
                return {"ok": False, "error": f"Failed to capture screenshot: {exc2}"}

        self.guard.audit("capture_screenshot", str(out_path), "success")
        return {
            "ok": True,
            "path": str(out_path),
            "width": img.width,
            "height": img.height,
        }

    @staticmethod
    def encode_image_for_vision(image_path: str | Path, max_dim: int = 1440) -> str:
        """Resize if oversized and encode as base64 data URI for OpenAI vision API."""
        p = Path(image_path)
        with Image.open(p) as img:
            rgb = img.convert("RGB")
            if max(rgb.width, rgb.height) > max_dim:
                rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=85)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
