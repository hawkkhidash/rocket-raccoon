"""Live Rocket Vision streaming service: adaptive capture, change detection, hybrid context & privacy."""

from __future__ import annotations

from collections import deque
import math
import re
import threading
import time
from typing import Any, Callable
import urllib.parse

from core.config import ConfigManager
from tools.registry import ToolRegistry
from tools.screen_capture import CapturedFrame, ScreenCaptureManager, ScreenFrameBuffer
from tools.screen_inspector import ScreenContextSnapshot, ScreenLinkInfo, normalize_and_validate_url

VISION_OFF = "OFF"
VISION_ACTIVATING = "ACTIVATING"
VISION_ACTIVE = "ACTIVE"
VISION_PAUSED = "PAUSED"
VISION_ERROR = "ERROR"


def parse_vision_voice_command(text: str) -> str | None:
    """Detect direct voice/text lifecycle commands for Rocket Vision ('start', 'stop', 'pause', 'resume')."""
    low = re.sub(r"^(?:hey\s+rocket[,\s]*|rocket[,\s]*)", "", (text or "").strip().lower()).strip().rstrip(".!?")
    low = re.sub(r"\s+(?:please|right\s+now|now)$", "", low).strip()
    if not low:
        return None
    if low in (
        "look at my screen",
        "start screen vision",
        "enable screen vision",
        "turn on screen vision",
        "turn on rocket vision",
        "start rocket vision",
        "watch my screen",
        "share my screen",
        "share screen",
        "rocket vision on",
        "start vision",
    ):
        return "start"
    if low in (
        "stop watching my screen",
        "stop screen vision",
        "stop rocket vision",
        "turn off screen vision",
        "turn off rocket vision",
        "disable screen vision",
        "stop sharing screen",
        "stop sharing my screen",
        "rocket vision off",
        "stop vision",
    ):
        return "stop"
    if low in (
        "pause screen vision",
        "pause rocket vision",
        "pause watching my screen",
        "pause vision",
    ):
        return "pause"
    if low in (
        "resume screen vision",
        "resume rocket vision",
        "resume watching my screen",
        "unpause screen vision",
        "continue screen vision",
        "resume vision",
    ):
        return "resume"
    return None


def _box_distance(px: int, py: int, link: ScreenLinkInfo) -> float:
    """Shortest Euclidean distance from pointer (px, py) to link bounding box (0 if inside)."""
    if link.right <= link.left or link.bottom <= link.top:
        return float("inf")
    dx = max(link.left - px, 0, px - link.right)
    dy = max(link.top - py, 0, py - link.bottom)
    return math.hypot(dx, dy)


def select_screen_link(
    links: list[ScreenLinkInfo],
    ordinal: int | None = None,
    query: str = "",
    pointing: bool = False,
    cursor_pos: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Select an exact visible link by ordinal, keyword, pointer proximity, or single-link auto-open."""
    safe_links = [lk for lk in (links or []) if normalize_and_validate_url(lk.url)]
    if not safe_links:
        return {"ok": False, "error": "I don't see any clickable links or URLs on your screen right now."}

    # 1. Pointer proximity ("open the link I am pointing at")
    if pointing:
        if cursor_pos is None:
            return {"ok": False, "error": "I couldn't read your mouse cursor position."}
        px, py = cursor_pos
        scored_dist = sorted(
            ((_box_distance(px, py, lk), lk) for lk in safe_links),
            key=lambda item: item[0],
        )
        best_dist, best_link = scored_dist[0]
        if best_dist > 180.0:
            if len(safe_links) == 1:
                return {"ok": True, "link": safe_links[0], "reason": "single_visible_link"}
            return {
                "ok": False,
                "needs_clarification": True,
                "candidates": [
                    {"index": i + 1, "url": lk.url, "title": lk.display_text}
                    for i, lk in enumerate(safe_links[:5])
                ],
                "error": "Your cursor isn't near any detected link. Which one did you want?",
            }
        # If two distinct links are nearly equidistant near the cursor, ask cleanly
        if len(scored_dist) > 1 and (scored_dist[1][0] - best_dist) < 12.0 and best_dist > 0.0:
            cands = [scored_dist[0][1], scored_dist[1][1]]
            return {
                "ok": False,
                "needs_clarification": True,
                "candidates": [
                    {"index": i + 1, "url": lk.url, "title": lk.display_text}
                    for i, lk in enumerate(cands)
                ],
                "error": "Two links are right next to your cursor.",
            }
        return {"ok": True, "link": best_link, "reason": "pointer_proximity"}

    # 2. Explicit ordinal ("second link")
    if ordinal is not None:
        if 1 <= ordinal <= len(safe_links):
            return {"ok": True, "link": safe_links[ordinal - 1], "reason": f"ordinal_{ordinal}"}
        return {"ok": False, "error": f"I only see {len(safe_links)} link(s) on your screen, not link #{ordinal}."}

    # 3. Keyword / domain match ("YouTube link", "GitHub link")
    q = (query or "").strip().lower()
    if q:
        q_tokens = [t for t in re.findall(r"[a-z0-9]+", q) if len(t) >= 2]
        scored: list[tuple[int, ScreenLinkInfo]] = []
        for lk in safe_links:
            parsed = urllib.parse.urlparse(lk.url)
            host = (parsed.hostname or "").lower()
            hay = f"{lk.display_text} {lk.url}".lower()
            score = 0
            if q == host or q == host.removeprefix("www."):
                score += 120
            elif q in host:
                score += 90
            elif q in hay:
                score += 65
            else:
                hits = sum(1 for tok in q_tokens if tok in hay)
                if hits:
                    score += hits * 25
            if score > 0:
                scored.append((score, lk))

        if not scored:
            return {"ok": False, "error": f"I don't see a visible link matching '{query}' on your screen."}

        scored.sort(key=lambda item: item[0], reverse=True)
        top_score = scored[0][0]
        tied = [lk for sc, lk in scored if sc == top_score]
        if len(tied) == 1 or (len(scored) > 1 and top_score - scored[1][0] >= 20):
            return {"ok": True, "link": scored[0][1], "reason": "keyword_match"}
        return {
            "ok": False,
            "needs_clarification": True,
            "candidates": [
                {"index": i + 1, "url": lk.url, "title": lk.display_text}
                for i, lk in enumerate(tied[:5])
            ],
            "error": f"I see {len(tied)} links matching '{query}'. Which one?",
        }

    # 4. Generic command ("open this link", "open the link on my screen", "click that website")
    if len(safe_links) == 1:
        return {"ok": True, "link": safe_links[0], "reason": "single_visible_link"}

    return {
        "ok": False,
        "needs_clarification": True,
        "candidates": [
            {"index": i + 1, "url": lk.url, "title": lk.display_text}
            for i, lk in enumerate(safe_links[:5])
        ],
        "error": f"I see {len(safe_links)} links on your screen.",
    }


class RocketVisionService:
    """Manages continuous non-blocking screen vision, change detection, and live AI context."""

    def __init__(
        self,
        config: ConfigManager,
        tools: ToolRegistry,
    ) -> None:
        self.config = config
        self.tools = tools
        self.capture: ScreenCaptureManager = tools.screen_capture
        self.inspector = tools.screen_inspector
        self.buffer = ScreenFrameBuffer(maxlen=6)

        self._lock = threading.RLock()
        self._state: str = VISION_OFF
        self._source_id: str = "monitor:1"
        self._source_label: str = "Primary Screen"
        self._last_error: str = ""
        self._latest_snapshot: ScreenContextSnapshot | None = None
        self._recent_events: deque[str] = deque(maxlen=12)

        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._on_state_changed: Callable[[str, str], None] | None = None
        self._on_frame_updated: Callable[[dict[str, Any]], None] | None = None
        self._on_screen_event: Callable[[str], None] | None = None

        self.tools.desktop.set_latest_frame_provider(self.get_latest_frame)

    def set_callbacks(
        self,
        on_state_changed: Callable[[str, str], None] | None = None,
        on_frame_updated: Callable[[dict[str, Any]], None] | None = None,
        on_screen_event: Callable[[str], None] | None = None,
    ) -> None:
        self._on_state_changed = on_state_changed
        self._on_frame_updated = on_frame_updated
        self._on_screen_event = on_screen_event

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._state == VISION_ACTIVE

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._state in (VISION_ACTIVATING, VISION_ACTIVE, VISION_PAUSED)

    @property
    def source_id(self) -> str:
        with self._lock:
            return self._source_id

    @property
    def source_label(self) -> str:
        with self._lock:
            return self._source_label

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    def get_quality(self) -> str:
        q = getattr(self.config.settings, "vision_quality", "balanced")
        return q if q in ("low", "balanced", "high") else "balanced"

    def set_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        self.config.settings.vision_quality = q
        self.config.save_settings()

    def _emit_state(self, state: str, detail: str = "") -> None:
        with self._lock:
            self._state = state
            if state == VISION_ERROR:
                self._last_error = detail
            elif state in (VISION_OFF, VISION_ACTIVE):
                self._last_error = ""
        if self._on_state_changed:
            try:
                self._on_state_changed(state, detail)
            except Exception:
                pass

    def get_latest_frame(self) -> CapturedFrame | None:
        return self.buffer.latest()

    def get_latest_snapshot(self) -> ScreenContextSnapshot | None:
        with self._lock:
            return self._latest_snapshot

    def get_recent_events(self) -> list[str]:
        with self._lock:
            return list(self._recent_events)

    def get_visible_links(self, fresh: bool = True) -> list[ScreenLinkInfo]:
        """Return currently detected safe visible screen links, refreshing OCR/DOM if requested."""
        snap = self.get_latest_snapshot()
        if fresh or snap is None or not snap.visible_links:
            ctx = self.get_live_visual_context(fresh=fresh, run_ocr=True)
            if ctx.get("ok") and ctx.get("snapshot") is not None:
                snap = ctx["snapshot"]
        return list(snap.visible_links) if snap is not None else []

    def resolve_and_open_screen_link(
        self,
        ordinal: int | None = None,
        query: str = "",
        pointing: bool = False,
        fresh: bool = True,
    ) -> dict[str, Any]:
        """Identify the intended visible link from live screen capture and open + verify it."""
        if not self.is_active:
            return {
                "ok": False,
                "vision_off": True,
                "error": "Rocket Vision is off right now. Click the eye icon or say 'Look at my screen' first.",
            }

        links = self.get_visible_links(fresh=fresh)
        cursor_pos = self.inspector.get_cursor_pos() if pointing else None
        sel = select_screen_link(
            links=links,
            ordinal=ordinal,
            query=query,
            pointing=pointing,
            cursor_pos=cursor_pos,
        )
        if not sel.get("ok"):
            return sel

        chosen: ScreenLinkInfo = sel["link"]
        return self.open_detected_link(chosen)

    def open_detected_link(self, link: ScreenLinkInfo) -> dict[str, Any]:
        """Safely open a validated screen link and verify browser navigation/opening."""
        safe_url = normalize_and_validate_url(link.url)
        if not safe_url:
            self.tools.guard.audit("open_screen_link", link.url, "blocked_unsafe_url")
            return {"ok": False, "error": f"Blocked unsafe or invalid URL: '{link.url}'."}

        res = self.tools.apps.open_website(safe_url)
        if not res.get("ok"):
            self.tools.guard.audit("open_screen_link", safe_url, "failed", res.get("error", ""))
            return {"ok": False, "error": res.get("error", "Failed to open link.")}

        # Verify: check Chrome CDP tab registry (if attached) or foreground browser window
        verified = False
        host = (urllib.parse.urlparse(safe_url).hostname or "").lower().removeprefix("www.")
        time.sleep(0.18)
        try:
            if getattr(self.tools.browser, "cdp", None) and self.tools.browser.cdp.is_connected():
                tabs = self.tools.browser.sync_tab_registry()
                if any(host and host in (t.get("url") or "").lower() for t in tabs):
                    verified = True
        except Exception:
            pass

        if not verified:
            try:
                win = self.inspector.get_active_window_info()
                proc = (win.get("process") or "").lower()
                if proc in ("chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"):
                    verified = True
            except Exception:
                pass

        self.tools.guard.audit("open_screen_link", safe_url, "verified" if verified else "opened")
        return {
            "ok": True,
            "url": safe_url,
            "title": link.display_text or safe_url,
            "source": link.source,
            "verified": verified,
        }

    def start(
        self,
        source_id: str = "monitor:1",
        source_label: str = "",
        permission_granted: bool = False,
    ) -> bool:
        """Start continuous live screen capture if permitted."""
        if getattr(self.config.settings, "vision_require_permission", True) and not permission_granted:
            self.tools.guard.audit("rocket_vision_start", source_id, "denied_no_permission")
            return False

        self.stop()
        with self._lock:
            self._source_id = source_id or "monitor:1"
            self._source_label = source_label or source_id or "Screen"
            self._recent_events.clear()
            self._latest_snapshot = None

        self._stop_event.clear()
        self._pause_event.clear()
        self._emit_state(VISION_ACTIVATING, f"Connecting to {self._source_label}...")
        self.tools.guard.audit("rocket_vision_start", self._source_id, "approved")

        self._thread = threading.Thread(
            target=self._capture_loop,
            name="RocketVisionStream",
            daemon=True,
        )
        self._thread.start()
        return True

    def pause(self) -> None:
        with self._lock:
            if self._state != VISION_ACTIVE:
                return
        self._pause_event.set()
        self.tools.guard.audit("rocket_vision_pause", self._source_id, "success")
        self._emit_state(VISION_PAUSED, f"Paused ({self._source_label})")

    def resume(self) -> None:
        with self._lock:
            if self._state != VISION_PAUSED:
                return
        self._pause_event.clear()
        self.tools.guard.audit("rocket_vision_resume", self._source_id, "success")
        self._emit_state(VISION_ACTIVE, f"Live: {self._source_label}")

    def stop(self) -> None:
        """Immediately halt live screen capture and dispose all in-memory frames."""
        was_running = self.is_running
        self._stop_event.set()
        self._pause_event.clear()
        t = self._thread
        if t is not None and t.is_alive() and threading.current_thread() is not t:
            t.join(timeout=1.5)
        self._thread = None
        self.buffer.clear()
        with self._lock:
            self._latest_snapshot = None
        if was_running:
            self.tools.guard.audit("rocket_vision_stop", self._source_id, "success")
        self._emit_state(VISION_OFF, "Screen vision stopped")

    def _capture_loop(self) -> None:
        prev_frame: CapturedFrame | None = None
        last_win_sig: tuple[int, str] = (0, "")
        last_ocr_at: float = 0.0
        first_ready = False
        consecutive_errors = 0

        while not self._stop_event.is_set():
            if self._pause_event.is_set():
                self._stop_event.wait(0.20)
                continue

            quality = self.get_quality()
            prof = self.capture.get_quality_profile(quality)
            interval_s = float(prof["capture_interval_s"])
            t0 = time.monotonic()

            try:
                frame = self.capture.grab_frame(
                    source_id=self._source_id,
                    quality=quality,
                    prev_frame=prev_frame,
                    window_controller=self.tools.windows,
                )
                consecutive_errors = 0
            except Exception as exc:
                consecutive_errors += 1
                self.config.logger.warning("Rocket Vision capture error (%d): %s", consecutive_errors, exc)
                if consecutive_errors >= 3:
                    self._emit_state(VISION_ERROR, str(exc))
                    break
                self._stop_event.wait(0.4)
                continue

            if self._stop_event.is_set():
                frame.image.close()
                break

            with self._lock:
                self._source_label = frame.source_label
            self.buffer.push(frame)

            win_info = self.inspector.get_active_window_info(
                preferred_hwnd=int(self._source_id.split(":", 1)[1]) if self._source_id.startswith("window:") else 0
            )
            win_sig = (int(win_info.get("hwnd") or 0), str(win_info.get("title") or ""))
            window_changed = win_sig != last_win_sig

            if not first_ready:
                first_ready = True
                self._emit_state(VISION_ACTIVE, f"Live: {frame.source_label}")

            if frame.significant or window_changed or self._latest_snapshot is None:
                now = time.monotonic()
                do_ocr = (now - last_ocr_at) >= float(prof["ai_cooldown_s"]) or window_changed or frame.change_type in (
                    "initial",
                    "scene_change",
                    "popup_or_region",
                )
                redact = getattr(self.config.settings, "vision_privacy_redaction", True)
                snap = self.inspector.build_snapshot(frame, run_ocr=do_ocr, redact=redact)
                if do_ocr:
                    last_ocr_at = now
                with self._lock:
                    self._latest_snapshot = snap

                # Record concise screen change history
                event_note = ""
                if window_changed and snap.active_title:
                    event_note = f"Switched window: {snap.active_title[:55]} ({snap.active_app})"
                elif frame.change_type == "popup_or_region":
                    event_note = f"Popup or region update in {snap.active_title[:45] or snap.active_app}"
                elif frame.change_type == "resolution_change":
                    event_note = f"Display resolution changed to {frame.raw_width}x{frame.raw_height}"
                elif frame.change_type == "scene_change":
                    event_note = f"Scene changed in {snap.active_title[:45] or snap.active_app}"

                if event_note:
                    ts = time.strftime("%H:%M:%S")
                    with self._lock:
                        self._recent_events.append(f"[{ts}] {event_note}")
                    if self._on_screen_event:
                        try:
                            self._on_screen_event(event_note)
                        except Exception:
                            pass

                if self._on_frame_updated:
                    try:
                        self._on_frame_updated(
                            {
                                "frame_id": frame.frame_id,
                                "source_label": frame.source_label,
                                "active_title": snap.active_title,
                                "active_app": snap.active_app,
                                "change_type": frame.change_type,
                                "diff_score": frame.diff_score,
                                "is_sensitive": snap.is_sensitive_window or bool(snap.sensitive_rects),
                            }
                        )
                    except Exception:
                        pass

            last_win_sig = win_sig
            prev_frame = frame

            elapsed = time.monotonic() - t0
            sleep_for = max(0.08, interval_s - elapsed)
            self._stop_event.wait(sleep_for)

    def get_live_visual_context(
        self,
        fresh: bool = True,
        run_ocr: bool = True,
    ) -> dict[str, Any]:
        """Return fresh privacy-masked JPEG data URI + hybrid UIA/DOM/OCR snapshot for live AI conversation."""
        with self._lock:
            state = self._state
            src_id = self._source_id
            quality = self.get_quality()

        if state != VISION_ACTIVE:
            return {"ok": False, "error": f"Rocket Vision is currently {state}."}

        frame = self.buffer.latest()
        if fresh or frame is None:
            try:
                frame = self.capture.grab_frame(
                    source_id=src_id,
                    quality=quality,
                    prev_frame=frame,
                    window_controller=self.tools.windows,
                )
                self.buffer.push(frame)
            except Exception as exc:
                if frame is None:
                    return {"ok": False, "error": f"Live capture failed: {exc}"}

        redact = getattr(self.config.settings, "vision_privacy_redaction", True)
        snap = self.inspector.build_snapshot(frame, run_ocr=run_ocr, redact=redact)
        with self._lock:
            self._latest_snapshot = snap

        if redact and snap.is_sensitive_window:
            return {
                "ok": True,
                "sensitive_blocked": True,
                "data_uri": "",
                "snapshot": snap,
                "recent_events": self.get_recent_events(),
                "context_text": (
                    f"Privacy Guard Active: The currently focused window ('{snap.active_title}', {snap.active_app}) "
                    "appears to be a password/credential prompt. Screen image was withheld from cloud AI for security."
                ),
            }

        prof = self.capture.get_quality_profile(quality)
        send_img = (
            self.capture.apply_privacy_masks(frame, snap.sensitive_rects)
            if (redact and snap.sensitive_rects)
            else frame.image
        )
        try:
            data_uri = self.capture.encode_image_for_vision(send_img, jpeg_quality=int(prof["jpeg_quality"]))
        finally:
            if send_img is not frame.image:
                send_img.close()

        events = self.get_recent_events()
        ctx_text = snap.format_for_llm()
        if events:
            ctx_text += "\nRecent Screen Timeline:\n" + "\n".join(f"  - {e}" for e in events[-5:])

        return {
            "ok": True,
            "sensitive_blocked": False,
            "data_uri": data_uri,
            "snapshot": snap,
            "frame": frame,
            "recent_events": events,
            "context_text": ctx_text,
        }
