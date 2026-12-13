"""ROCKET AI — Transparent Floating Desktop Hologram Overlay (True Alpha Transparency, Zero Backdrop)."""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.config import get_bundle_root
from core.vision_service import (
    VISION_ACTIVE,
    VISION_ACTIVATING,
    VISION_ERROR,
    VISION_OFF,
    VISION_PAUSED,
)
from tools.system_control import SystemController
from ui.chat_widget import RocketVisionButton, _MicOrbButton
from ui.hud_widgets import make_tactical_icon


class HolographicDesktopStage(QWidget):
    """Pure alpha-transparent floating Rocket hologram with rotating circular scanning rings & particles."""

    _FB_EYE_L = (0.384, 0.265)
    _FB_EYE_R = (0.562, 0.262)
    _FB_MOUTH = (0.470, 0.333)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("background: transparent;")
        self.setMinimumSize(460, 460)
        self._state = "Idle"
        self._phase = 0.0
        self._audio_level = 0.0
        self._quality = "balanced"

        assets_dir = get_bundle_root() / "ui" / "assets"
        holo_p = assets_dir / "rocket_hologram_hd.png"
        hd_p = assets_dir / "rocket_fullbody_hd.png"
        chosen = holo_p if holo_p.exists() else (hd_p if hd_p.exists() else (assets_dir / "rocket_fullbody.png"))
        self._avatar_pixmap = QPixmap(str(chosen)) if chosen.exists() else QPixmap()

        self._ring_cache: QPixmap | None = None
        self._ring_cache_key: tuple[int, int, float, str] | None = None
        self._sprite_rect = QRectF()

        # Viseme & expression state synchronized to TTS
        self._mouth_target = 0.0
        self._mouth_open = 0.0
        self._spread_target = 0.0
        self._spread_x = 0.0
        self._teeth_target = 0.0
        self._teeth = 0.0
        self._pressed_target = 0.0
        self._pressed = 0.0
        self._speech_energy_target = 0.0
        self._speech_energy = 0.0
        self._last_viseme_at = 0.0

        now_t = time.monotonic()
        self._next_blink_at = now_t + random.uniform(2.8, 5.2)
        self._blink_started_at = 0.0
        self._blink = 0.0

        self._exec_burst = 0.0
        self._error_pulse = 0.0
        self._light_energy = 0.45

        rng = random.Random(77)
        self._bubbles: list[tuple[float, float, float, float, bool]] = []
        for i in range(18):
            ang = rng.uniform(0.0, math.tau)
            dist = rng.uniform(0.32, 0.94)
            r = rng.uniform(3.2, 10.5)
            hollow = (i % 3 != 0)
            self._bubbles.append((math.cos(ang) * dist, math.sin(ang) * dist, r, rng.uniform(0.0, 6.28), hollow))

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def _apply_timer_interval(self) -> None:
        if not self.isVisible():
            return
        if self._quality == "low":
            interval = 50 if self._state == "Speaking" else 80
        elif self._quality == "high":
            interval = 26 if self._state == "Speaking" else 34
        else:
            interval = 34 if self._state == "Speaking" else 44
        self._timer.start(interval)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_timer_interval()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def cleanup(self) -> None:
        self._timer.stop()

    def set_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        if q != self._quality:
            self._quality = q
            self._ring_cache_key = None
            self._apply_timer_interval()
            self.update()

    def set_state(self, state: str) -> None:
        prev = self._state
        self._state = state
        if state == "Executing":
            self._exec_burst = 1.0
        elif state == "Error":
            self._error_pulse = 1.0
        if state != "Speaking":
            self._mouth_target = 0.0
            self._spread_target = 0.0
            self._teeth_target = 0.0
            self._pressed_target = 0.0
            self._speech_energy_target = 0.0
        if state != prev:
            self._apply_timer_interval()
            self.update()

    def set_audio_level(self, level: float) -> None:
        self._audio_level = max(0.0, min(1.0, float(level)))

    def set_speech_viseme(
        self,
        open_y: float,
        spread_x: float,
        teeth: float,
        pressed: float,
        energy: float,
    ) -> None:
        self._mouth_target = max(0.0, min(1.0, float(open_y)))
        self._spread_target = max(-1.0, min(1.0, float(spread_x)))
        self._teeth_target = max(0.0, min(1.0, float(teeth)))
        self._pressed_target = max(0.0, min(1.0, float(pressed)))
        self._speech_energy_target = max(0.0, min(1.0, float(energy)))
        self._last_viseme_at = time.monotonic()

    def _tick(self) -> None:
        now = time.monotonic()
        if self._blink_started_at <= 0.0 and now >= self._next_blink_at:
            self._blink_started_at = now
        if self._blink_started_at > 0.0:
            elapsed = now - self._blink_started_at
            dur = 0.14
            if elapsed >= dur:
                self._blink = 0.0
                self._blink_started_at = 0.0
                self._next_blink_at = now + random.uniform(3.2, 6.0)
            else:
                self._blink = math.sin((elapsed / dur) * math.pi)
        else:
            self._blink = 0.0

        if self._state == "Speaking":
            step = 0.18
            if (now - self._last_viseme_at) <= 0.32:
                mt, st, tt, pt, et = (
                    self._mouth_target,
                    self._spread_target,
                    self._teeth_target,
                    self._pressed_target,
                    self._speech_energy_target,
                )
            else:
                mt = 0.14 + 0.56 * abs(math.sin(self._phase * 2.5))
                st = 0.22 * math.sin(self._phase * 1.9)
                tt = 0.42 if mt > 0.25 else 0.1
                pt = 0.0
                et = 0.45 + 0.45 * mt
            self._mouth_open += (mt - self._mouth_open) * 0.70
            self._spread_x += (st - self._spread_x) * 0.65
            self._teeth += (tt - self._teeth) * 0.65
            self._pressed += (pt - self._pressed) * 0.65
            self._speech_energy += (et - self._speech_energy) * 0.55
            target_light = 0.78 + 0.22 * self._speech_energy
        else:
            self._mouth_open *= 0.55
            self._spread_x *= 0.55
            self._teeth *= 0.55
            self._pressed *= 0.55
            self._speech_energy *= 0.60
            step = 0.075 if self._state in ("Thinking", "Executing") else (0.05 if self._state == "Listening" else 0.025)
            target_light = 0.70 if self._state == "Listening" else (0.60 if self._state in ("Thinking", "Executing") else 0.46)

        self._light_energy += (target_light - self._light_energy) * 0.20
        self._exec_burst *= 0.85
        self._error_pulse *= 0.90
        self._phase = (self._phase + step) % (math.tau * 8.0)
        if self.isVisible():
            self.update()

    def _draw_star_flare(
        self,
        p: QPainter,
        x: float,
        y: float,
        r: float,
        intensity: float,
        color: QColor | None = None,
    ) -> None:
        """Draw premultiplied alpha-safe colored/white lens flare star (clean over real desktop)."""
        col = color or QColor(0, 217, 255)
        g = QRadialGradient(QPointF(x, y), r)
        g.setColorAt(0.0, QColor(242, 254, 255, int(235 * intensity)))
        g.setColorAt(0.32, QColor(col.red(), col.green(), col.blue(), int(165 * intensity)))
        g.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), r, r)

        p.setPen(QPen(QColor(235, 254, 255, int(215 * intensity)), 1.5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(x - r * 1.05, y), QPointF(x + r * 1.05, y))
        p.drawLine(QPointF(x, y - r * 1.05), QPointF(x, y + r * 1.05))

    def _rebuild_ring_cache(self, width: int, height: int, dpr: float) -> None:
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = float(width), float(height)
        cx = w * 0.50
        cy = h * 0.50
        ring_r = min(w, h) * 0.415

        # 1. Translucent Multi-Tone Volumetric Halo (alpha fades strictly to 0 at edges)
        aura = QRadialGradient(QPointF(cx, cy), ring_r * 1.12)
        aura.setColorAt(0.0, QColor(0, 214, 255, 118))
        aura.setColorAt(0.42, QColor(32, 112, 255, 64))
        aura.setColorAt(0.72, QColor(145, 58, 255, 28))
        aura.setColorAt(0.90, QColor(0, 190, 255, 10))
        aura.setColorAt(1.0, QColor(0, 217, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(aura)
        p.drawEllipse(QPointF(cx, cy), ring_r * 1.12, ring_r * 1.12)

        # 2. Subtle base guide circles & cardinal lens flare anchors
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 190, 255, 58), 11.0))
        p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)
        p.setPen(QPen(QColor(150, 245, 255, 145), 1.4))
        p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)
        p.setPen(QPen(QColor(110, 145, 255, 110), 1.1))
        p.drawEllipse(QPointF(cx, cy), ring_r * 0.89, ring_r * 0.89)

        # Subtle cardinal flares with Cyan / Violet-Blue tint
        self._draw_star_flare(p, cx, cy - ring_r, 26.0, 0.84, QColor(0, 232, 255))
        self._draw_star_flare(p, cx, cy + ring_r, 26.0, 0.84, QColor(0, 232, 255))
        self._draw_star_flare(p, cx - ring_r, cy, 24.0, 0.78, QColor(175, 75, 255))
        self._draw_star_flare(p, cx + ring_r, cy, 24.0, 0.78, QColor(255, 68, 128))

        p.end()
        self._ring_cache = pix
        self._ring_cache_key = (width, height, dpr, self._quality)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = float(self.width()), float(self.height())
        dpr = max(1.0, float(self.devicePixelRatioF()))
        cx, cy = w * 0.50, h * 0.50
        ring_r = min(w, h) * 0.415

        key = (self.width(), self.height(), dpr, self._quality)
        if self._ring_cache is None or self._ring_cache_key != key:
            self._rebuild_ring_cache(self.width(), self.height(), dpr)

        if self._ring_cache is not None:
            p.drawPixmap(0, 0, self._ring_cache)

        le = self._light_energy
        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.5)
        speed_mult = (
            2.1 if self._state in ("Thinking", "Executing") else
            (1.6 if self._state == "Speaking" else (1.35 if self._state == "Listening" else 1.0))
        )

        # Gentle multi-color ambient pulse behind Rocket
        pulse_g = QRadialGradient(QPointF(cx, cy), ring_r * 0.86)
        pulse_g.setColorAt(0.0, QColor(0, 224, 255, int((52 + 48 * pulse) * le)))
        pulse_g.setColorAt(0.55, QColor(115, 72, 255, int((22 + 24 * (1.0 - pulse)) * le)))
        pulse_g.setColorAt(1.0, QColor(0, 217, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(pulse_g)
        p.drawEllipse(QPointF(cx, cy), ring_r * 0.86, ring_r * 0.86)

        # 1. Rotating Outer Chromatic Segmented Telemetry Ring (CW smooth chromatic sweep)
        p.save()
        p.translate(cx, cy)
        outer_deg = (math.degrees(self._phase) * 14.0 * speed_mult) % 360.0
        p.rotate(outer_deg)

        cg_outer = QConicalGradient(QPointF(0, 0), 0.0)
        cg_outer.setColorAt(0.00, QColor(0, 240, 255, 225))     # Electric Cyan
        cg_outer.setColorAt(0.22, QColor(41, 121, 255, 220))    # Neon Cobalt
        cg_outer.setColorAt(0.45, QColor(180, 72, 255, 225))    # Vivid Violet
        cg_outer.setColorAt(0.68, QColor(255, 51, 102, 220))    # Crimson Rose
        cg_outer.setColorAt(0.84, QColor(255, 184, 77, 220))    # Warm Amber-Gold
        cg_outer.setColorAt(1.00, QColor(0, 240, 255, 225))     # Electric Cyan

        # Rotating dashed degree tick ring
        for deg in range(0, 360, 5):
            rad = math.radians(deg)
            is_maj = deg % 20 == 0
            r0 = ring_r * (0.932 if is_maj else 0.964)
            r1 = ring_r * (1.064 if is_maj else 1.018)
            p.setPen(QPen(cg_outer, 2.3 if is_maj else 1.15, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(
                QPointF(math.cos(rad) * r0, math.sin(rad) * r0),
                QPointF(math.cos(rad) * r1, math.sin(rad) * r1),
            )

        # Glowing segmented chromatic arc blocks on outer perimeter
        r_seg = ring_r * 1.042
        seg_rect = QRectF(-r_seg, -r_seg, r_seg * 2, r_seg * 2)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(cg_outer, 4.4, Qt.SolidLine, Qt.FlatCap))
        for sd, sp in [(10, 26), (56, 18), (102, 26), (148, 20), (194, 26), (240, 18), (286, 28), (334, 18)]:
            p.drawArc(seg_rect, sd * 16, sp * 16)
        p.restore()

        # 2. Counter-Rotating Dual-Color Inner HUD Rings (CCW Violet/Crimson & CW Cyan/Emerald)
        p.save()
        p.translate(cx, cy)
        p.setBrush(Qt.NoBrush)

        # Ring A (CCW Violet -> Crimson Rose gradient arcs)
        ccw_deg = -(math.degrees(self._phase) * 24.0 * speed_mult) % 360.0
        cg_inner_a = QConicalGradient(QPointF(0, 0), ccw_deg)
        cg_inner_a.setColorAt(0.0, QColor(255, 56, 118, 230))
        cg_inner_a.setColorAt(0.5, QColor(180, 74, 255, 230))
        cg_inner_a.setColorAt(1.0, QColor(255, 56, 118, 230))
        r_a = ring_r * 0.945
        rect_a = QRectF(-r_a, -r_a, r_a * 2, r_a * 2)
        p.setPen(QPen(cg_inner_a, 2.8, Qt.SolidLine, Qt.RoundCap))
        for sd in (0, 120, 240):
            p.drawArc(rect_a, int((ccw_deg + sd) * 16), 54 * 16)

        # Ring B (CW Cyan -> Aurora Teal gradient arcs)
        cw_deg = (math.degrees(self._phase) * 32.0 * speed_mult) % 360.0
        cg_inner_b = QConicalGradient(QPointF(0, 0), cw_deg)
        cg_inner_b.setColorAt(0.0, QColor(0, 245, 255, 230))
        cg_inner_b.setColorAt(0.5, QColor(0, 255, 195, 225))
        cg_inner_b.setColorAt(1.0, QColor(0, 245, 255, 230))
        r_b = ring_r * 0.89
        rect_b = QRectF(-r_b, -r_b, r_b * 2, r_b * 2)
        p.setPen(QPen(cg_inner_b, 2.2, Qt.SolidLine, Qt.RoundCap))
        for sd in (30, 150, 270):
            p.drawArc(rect_b, int((cw_deg + sd) * 16), 44 * 16)
        p.restore()

        # 3. Centered Floating Full-Body Cyan Hologram Rocket (subtle levitation float)
        if not self._avatar_pixmap.isNull():
            float_dy = math.sin(self._phase * 0.75) * 2.8
            target_h = max(210.0, ring_r * 1.66)
            target_w = target_h * (self._avatar_pixmap.width() / max(1.0, float(self._avatar_pixmap.height())))
            sw = max(16, int(round(target_w * dpr)))
            sh = max(16, int(round(target_h * dpr)))
            scaled = self._avatar_pixmap.scaled(sw, sh, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)

            sx0 = cx - target_w * 0.50
            sy0 = cy - target_h * 0.49 + float_dy
            self._sprite_rect = QRectF(sx0, sy0, target_w, target_h)
            p.drawPixmap(self._sprite_rect, scaled, QRectF(scaled.rect()))

        # 4. Multi-Color 3D Gyroscopic Elliptical Moving Rings & Comet Star Flares
        precess = math.sin(self._phase * 0.45) * 4.5
        orbits = [
            (-20.0 + precess, ring_r * 1.06, ring_r * 0.33, 1.05, QColor(0, 240, 255), QColor(41, 130, 255)),
            (20.0 - precess, ring_r * 1.04, ring_r * 0.31, -1.25, QColor(255, 58, 118), QColor(255, 180, 68)),
            (6.0, ring_r * 0.94, ring_r * 0.21, 0.85, QColor(186, 78, 255), QColor(0, 232, 255)),
            (-52.0 + precess * 0.6, ring_r * 0.92, ring_r * 0.26, -0.95, QColor(0, 255, 200), QColor(8, 145, 255)),
        ]
        if self._quality == "low":
            orbits = orbits[:2]

        for tilt_deg, rx, ry, spd, col1, col2 in orbits:
            p.save()
            p.translate(cx, cy + ring_r * 0.12)
            p.rotate(tilt_deg)
            p.setBrush(Qt.NoBrush)

            orb_grad = QLinearGradient(-rx, 0, rx, 0)
            orb_grad.setColorAt(0.0, QColor(col1.red(), col1.green(), col1.blue(), int(185 * le + 45)))
            orb_grad.setColorAt(0.5, QColor(215, 252, 255, int(190 * le + 40)))
            orb_grad.setColorAt(1.0, QColor(col2.red(), col2.green(), col2.blue(), int(185 * le + 45)))

            bloom_grad = QLinearGradient(-rx, 0, rx, 0)
            bloom_grad.setColorAt(0.0, QColor(col1.red(), col1.green(), col1.blue(), 68))
            bloom_grad.setColorAt(0.5, QColor(200, 245, 255, 52))
            bloom_grad.setColorAt(1.0, QColor(col2.red(), col2.green(), col2.blue(), 68))

            p.setPen(QPen(bloom_grad, 6.2))
            p.drawEllipse(QPointF(0, 0), rx, ry)
            p.setPen(QPen(orb_grad, 1.75))
            p.drawEllipse(QPointF(0, 0), rx, ry)

            # Travelling colored comet star flare along ellipse
            t_ang = self._phase * spd * speed_mult
            fx, fy = math.cos(t_ang) * rx, math.sin(t_ang) * ry
            self._draw_star_flare(p, fx, fy, 17.0, 0.76 * le + 0.24, col1)
            p.restore()

        # State-reactive waves & scanning beam
        if self._state == "Listening":
            prog = (self._phase * 0.28) % 1.0
            wr = ring_r * (0.78 + 0.26 * prog)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 232, 255, int((1.0 - prog) * (120 + 115 * max(0.3, self._audio_level)))), 2.5))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._state == "Thinking":
            prog = (self._phase * 0.35) % 1.0
            sy = (cy + ring_r * 0.75) - prog * (ring_r * 1.5)
            p.setPen(QPen(QColor(180, 110, 255, int(135 * (1.0 - prog))), 1.8))
            p.drawLine(QPointF(cx - ring_r * 0.68, sy), QPointF(cx + ring_r * 0.68, sy))
        elif self._exec_burst > 0.02:
            wr = ring_r * (0.88 + 0.22 * (1.0 - self._exec_burst))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(145, 252, 255, int(self._exec_burst * 215)), 3.0))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._state == "Error" or self._error_pulse > 0.05:
            ea = int(max(0.55 if self._state == "Error" else 0.0, self._error_pulse) * 215)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 48, 79, ea), 3.2))
            p.drawEllipse(QPointF(cx, cy), ring_r * 0.98, ring_r * 0.98)

        # Multi-colored floating holographic circles & luminous particles inside sphere
        b_limit = 8 if self._quality == "low" else (14 if self._quality == "balanced" else len(self._bubbles))
        bubble_palette = (
            QColor(0, 230, 255),
            QColor(180, 82, 255),
            QColor(255, 72, 130),
            QColor(0, 255, 200),
            QColor(255, 190, 80),
        )
        for idx, (bx_f, by_f, br, seed, hollow) in enumerate(self._bubbles[:b_limit]):
            drift = math.sin(self._phase * 0.7 + seed) * 5.5
            bx = cx + bx_f * ring_r * 0.78 + drift
            by = cy + by_f * ring_r * 0.72 + math.cos(self._phase * 0.55 + seed) * 4.5
            tw = 0.45 + 0.55 * math.sin(self._phase * 1.3 + seed)
            bc = bubble_palette[idx % len(bubble_palette)]
            if hollow:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(bc.red(), bc.green(), bc.blue(), int(155 * tw + 45)), 1.35))
                p.drawEllipse(QPointF(bx, by), br, br)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(bc.red(), bc.green(), bc.blue(), int(190 * tw + 45)))
                p.drawEllipse(QPointF(bx, by), br * 0.42, br * 0.42)

        if not self._sprite_rect.isNull():
            self._paint_face_motion(p, self._sprite_rect)

    def _paint_face_motion(self, p: QPainter, sr: QRectF) -> None:
        sw, sh = sr.width(), sr.height()
        sx0, sy0 = sr.x(), sr.y()
        eye_centers = [
            (sx0 + self._FB_EYE_L[0] * sw, sy0 + self._FB_EYE_L[1] * sh),
            (sx0 + self._FB_EYE_R[0] * sw, sy0 + self._FB_EYE_R[1] * sh),
        ]
        eye_rx, eye_ry = sw * 0.026, sw * 0.017

        if self._blink > 0.04:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(3, 18, 44, int(230 * min(1.0, self._blink * 1.15))))
            for ex, ey in eye_centers:
                p.drawEllipse(QPointF(ex, ey - eye_ry * 0.15), eye_rx * 1.1, max(1.5, eye_ry * 1.85 * self._blink))

        mx, my = sx0 + self._FB_MOUTH[0] * sw, sy0 + self._FB_MOUTH[1] * sh
        if self._mouth_open > 0.03:
            jaw_drop = self._mouth_open * sh * 0.020
            cav_rx = sw * max(0.018, 0.034 * (1.0 + 0.30 * self._spread_x))
            cav_ry = max(1.5, jaw_drop * 0.72)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(2, 14, 38, 240))
            p.drawEllipse(QPointF(mx, my + jaw_drop * 0.32), cav_rx, cav_ry)
            if self._teeth > 0.25 and self._mouth_open > 0.12:
                tw = cav_rx * 1.2
                th = max(1.2, min(cav_ry * 0.5, sh * 0.005 * self._teeth))
                p.setBrush(QColor(185, 248, 255, 210))
                p.drawRoundedRect(QRectF(mx - tw * 0.5, my + jaw_drop * 0.06, tw, th), 1.5, 1.5)


class HolographicDesktopWindow(QWidget):
    """True transparent frameless floating hologram overlay over the user's real Windows desktop."""

    send_requested = Signal(str)
    mic_toggled = Signal()
    stop_speaking_requested = Signal()
    vision_toggled = Signal()
    vision_pause_toggled = Signal()
    vision_stop_requested = Signal()
    vision_quality_changed = Signal(str)
    command_shortcut_requested = Signal(str)
    switch_interface_requested = Signal(str)
    roast_requested = Signal()
    minimize_requested = Signal()
    close_requested = Signal()

    def __init__(self, system_ctrl: SystemController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.system_ctrl = system_ctrl
        self._drag_pos: QPoint | None = None
        self._busy = False
        self._speaking = False
        self._listening = False
        self._quality = "balanced"
        self._roast_active = False

        # Genuine transparent window directly over user's real Windows desktop
        self.setWindowTitle("Rocket Hologram")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setStyleSheet("background: transparent;")

        self._build_ui()
        self._center_on_desktop()

    def _center_on_desktop(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            side = min(780, max(500, int(min(avail.width(), avail.height()) * 0.80)))
            self.resize(side, side)
            x = avail.x() + (avail.width() - side) // 2
            y = avail.y() + (avail.height() - side) // 2
            self.move(x, y)
        else:
            self.resize(680, 680)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        self.transcript_preview = QLabel("")
        self.transcript_preview.setAlignment(Qt.AlignCenter)
        self.transcript_preview.setStyleSheet(
            "color: #6EEBFF; font-style: italic; font-weight: 700; font-size: 12px; "
            "background: rgba(2, 12, 28, 0.72); border: 1px solid rgba(0, 217, 255, 0.40); "
            "border-radius: 10px; padding: 3px 10px;"
        )
        self.transcript_preview.setVisible(False)
        root.addWidget(self.transcript_preview, 0, Qt.AlignHCenter)

        # Central floating hologram character + rings ONLY
        self.orb = HolographicDesktopStage()
        root.addWidget(self.orb, 1)

        # Transient speech/reply caption pill (shown only when Rocket replies or speaks)
        self.response_banner = QFrame()
        self.response_banner.setMaximumWidth(560)
        self.response_banner.setStyleSheet(
            "QFrame { background-color: rgba(4, 14, 30, 0.86); "
            "border: 1px solid rgba(0, 217, 255, 0.52); border-radius: 12px; }"
        )
        rb_lay = QHBoxLayout(self.response_banner)
        rb_lay.setContentsMargins(12, 6, 8, 6)
        rb_lay.setSpacing(8)
        self.current_response_label = QLabel("")
        self.current_response_label.setWordWrap(True)
        self.current_response_label.setMaximumHeight(68)
        self.current_response_label.setStyleSheet(
            "color: #F0FAFF; font-size: 12px; border: none; background: transparent;"
        )
        rb_close = QPushButton("×")
        rb_close.setFixedSize(20, 20)
        rb_close.setStyleSheet("border: none; background: transparent; color: #90E6FF; font-weight: 800;")
        rb_close.clicked.connect(lambda: self.response_banner.setVisible(False))
        rb_lay.addWidget(self.current_response_label, 1)
        rb_lay.addWidget(rb_close, 0, Qt.AlignTop)
        self.response_banner.setVisible(False)
        root.addWidget(self.response_banner, 0, Qt.AlignHCenter)

        # Live Vision pill (only visible while actively sharing screen)
        self.vision_live_bar = QFrame()
        self.vision_live_bar.setMaximumWidth(520)
        self.vision_live_bar.setStyleSheet(
            "QFrame { background-color: rgba(4, 15, 32, 0.88); "
            "border: 1px solid rgba(0, 217, 255, 0.55); border-radius: 10px; }"
        )
        vl_lay = QHBoxLayout(self.vision_live_bar)
        vl_lay.setContentsMargins(10, 4, 8, 4)
        vl_lay.setSpacing(6)
        self.vision_badge_lbl = QLabel("● LIVE VISION")
        self.vision_badge_lbl.setStyleSheet("color: #00F5C4; font-size: 10.5px; font-weight: 800; background: transparent;")
        self.vision_activity_lbl = QLabel("Screen sharing active")
        self.vision_activity_lbl.setStyleSheet("color: #E8F8FF; font-size: 10.5px; background: transparent;")
        self.vision_pause_btn = QPushButton("Pause")
        self.vision_pause_btn.setFixedHeight(20)
        self.vision_pause_btn.clicked.connect(self.vision_pause_toggled.emit)
        self.vision_stop_btn = QPushButton("Stop")
        self.vision_stop_btn.setFixedHeight(20)
        self.vision_stop_btn.clicked.connect(self.vision_stop_requested.emit)
        vl_lay.addWidget(self.vision_badge_lbl)
        vl_lay.addWidget(self.vision_activity_lbl, 1)
        vl_lay.addWidget(self.vision_pause_btn)
        vl_lay.addWidget(self.vision_stop_btn)
        self.vision_live_bar.setVisible(False)
        root.addWidget(self.vision_live_bar, 0, Qt.AlignHCenter)

        # Auto-hidden hover micro-control capsule (strictly hidden at rest so desktop looks pure!)
        self.hover_controls = QFrame()
        self.hover_controls.setFixedHeight(42)
        self.hover_controls.setMaximumWidth(460)
        self.hover_controls.setStyleSheet(
            "QFrame { background-color: rgba(4, 16, 36, 0.86); "
            "border: 1px solid rgba(0, 217, 255, 0.50); border-radius: 21px; }"
        )
        hc = QHBoxLayout(self.hover_controls)
        hc.setContentsMargins(8, 4, 8, 4)
        hc.setSpacing(6)

        self.mic_btn = _MicOrbButton()
        self.mic_btn.setFixedSize(32, 32)
        self.mic_btn.clicked.connect(self.mic_toggled.emit)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Ask Rocket...")
        self.input_box.setStyleSheet(
            "QLineEdit { background: transparent; border: none; color: #F2FAFF; font-size: 12.5px; }"
        )
        self.input_box.returnPressed.connect(self._on_send_clicked)

        self.vision_btn = RocketVisionButton()
        self.vision_btn.setFixedSize(30, 30)
        self.vision_btn.clicked.connect(self.vision_toggled.emit)

        self.stop_btn = QPushButton("STOP")
        self.stop_btn.setFixedHeight(26)
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setStyleSheet(
            "QPushButton { background-color: rgba(255, 48, 79, 0.25); color: #FFD6DE; "
            "border: 1px solid #FF304F; border-radius: 13px; font-weight: 800; font-size: 9.5px; padding: 0 8px; }"
        )
        self.stop_btn.clicked.connect(self.stop_speaking_requested.emit)
        self.stop_btn.setVisible(False)

        self.send_btn = QPushButton()
        self.send_btn.setFixedSize(28, 28)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setIcon(make_tactical_icon("send", "#00D9FF", 16))
        self.send_btn.setToolTip("Send Command")
        self.send_btn.setStyleSheet(
            "QPushButton { background-color: rgba(0, 217, 255, 0.16); border: 1px solid rgba(0, 217, 255, 0.55); border-radius: 14px; }"
            "QPushButton:hover { background-color: rgba(0, 217, 255, 0.35); }"
        )
        self.send_btn.clicked.connect(self._on_send_clicked)

        self.settings_btn = QPushButton()
        self.settings_btn.setFixedSize(28, 28)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setIcon(make_tactical_icon("settings", "#88ECFF", 16))
        self.settings_btn.setToolTip("Settings & Interface Style")
        self.settings_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 14px; }"
            "QPushButton:hover { background-color: rgba(0, 217, 255, 0.22); }"
        )
        self.settings_btn.clicked.connect(lambda: self.command_shortcut_requested.emit("settings"))

        hc.addWidget(self.mic_btn)
        hc.addWidget(self.input_box, 1)
        hc.addWidget(self.vision_btn)
        hc.addWidget(self.stop_btn)
        hc.addWidget(self.send_btn)
        hc.addWidget(self.settings_btn)
        self.hover_controls.setVisible(False)
        root.addWidget(self.hover_controls, 0, Qt.AlignHCenter)

        # Hidden scroll feed holder so shared history APIs sync cleanly without desktop chrome
        self.scroll = QScrollArea()
        self.scroll.setVisible(False)
        self.feed_container = QWidget()
        self.feed_layout = QVBoxLayout(self.feed_container)
        self.feed_layout.addStretch(1)
        self.scroll.setWidget(self.feed_container)

    # --- Mouse Drag, Hover Controls & Context Menu ----------------------------

    def enterEvent(self, event) -> None:  # noqa: N802
        self.hover_controls.setVisible(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if not self.input_box.hasFocus() and not self._listening and not self._busy and not self._speaking:
            self.hover_controls.setVisible(False)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag_pos = None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.hover_controls.setVisible(True)
            self.input_box.setFocus()
            event.accept()

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: rgba(4, 15, 32, 0.94);
                color: #EAF8FF;
                border: 1px solid rgba(0, 217, 255, 0.55);
                border-radius: 10px;
                padding: 6px;
                font-size: 12px;
            }
            QMenu::item { padding: 6px 14px; border-radius: 5px; }
            QMenu::item:selected { background-color: rgba(0, 217, 255, 0.25); color: #FFFFFF; }
            """
        )
        act_mic = menu.addAction("Stop Listening" if self._listening else "Start Listening (Voice)")
        act_mic.triggered.connect(self.mic_toggled.emit)
        act_ask = menu.addAction("Show / Focus Quick Input")
        act_ask.triggered.connect(lambda: (self.hover_controls.setVisible(True), self.input_box.setFocus()))
        act_vis = menu.addAction("Toggle Live Screen Vision")
        act_vis.triggered.connect(self.vision_toggled.emit)
        menu.addSeparator()
        for label, key in [
            ("Tactical Diagnostic Scan", "tactical_scan"),
            ("Manage Files", "manage_files"),
            ("Open Apps & Automation", "open_apps"),
            ("PC Hardware Telemetry", "get_information"),
            ("Settings (Appearance / AI / Voice)", "settings"),
        ]:
            act = menu.addAction(label)
            act.triggered.connect(lambda _c=False, k=key: self.command_shortcut_requested.emit(k))

        act_roast = menu.addAction("Disengage Roast Mode" if self._roast_active else "Engage Roast Mode")
        act_roast.triggered.connect(self.roast_requested.emit)
        menu.addSeparator()
        act_orig = menu.addAction("Switch to Original Interface")
        act_orig.triggered.connect(lambda: self.switch_interface_requested.emit("original"))
        act_min = menu.addAction("Minimize Hologram")
        act_min.triggered.connect(self.minimize_requested.emit)
        act_exit = menu.addAction("Exit Rocket")
        act_exit.triggered.connect(self.close_requested.emit)
        menu.exec(global_pos)

    # --- Shared State Synchronization Contract -------------------------------

    def cleanup(self) -> None:
        self.orb.cleanup()

    def set_online_status(self, _text: str, _online: bool, _tooltip: str = "") -> None:
        pass

    def set_roast_active(self, active: bool) -> None:
        self._roast_active = active

    def set_visual_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        self._quality = q
        self.orb.set_quality(q)

    def set_audio_level(self, level: float) -> None:
        self.orb.set_audio_level(level)

    def set_status(self, state: str, _detail: str = "") -> None:
        self.orb.set_state(state)
        self.transcript_preview.setVisible(False)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.stop_btn.setVisible(self._busy or self._speaking)
        if busy:
            self.hover_controls.setVisible(True)

    def set_speaking_ui(self, speaking: bool) -> None:
        self._speaking = speaking
        self.stop_btn.setVisible(self._busy or self._speaking)

    def set_listening_ui(self, listening: bool) -> None:
        self._listening = listening
        self.mic_btn.set_listening(listening)
        if listening:
            self.hover_controls.setVisible(True)

    def set_vision_state(self, state: str, detail: str = "", quality: str = "balanced") -> None:
        st = (state or VISION_OFF).upper()
        self.vision_btn.set_vision_state(st, detail)
        if st == VISION_ACTIVE:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("● LIVE VISION")
            self.vision_pause_btn.setText("Pause")
            self.vision_activity_lbl.setText(detail or "Screen sharing active")
        elif st == VISION_PAUSED:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("❚❚ PAUSED")
            self.vision_pause_btn.setText("Resume")
            self.vision_activity_lbl.setText("Screen capture paused")
        elif st == VISION_ACTIVATING:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("◌ INITIALIZING...")
            self.vision_activity_lbl.setText(detail or "Starting vision...")
        elif st == VISION_ERROR:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("⚠ VISION ERROR")
            self.vision_activity_lbl.setText(detail or "Vision error")
        else:
            self.vision_live_bar.setVisible(False)

    def set_vision_activity(self, summary: str) -> None:
        if summary and self.vision_live_bar.isVisible():
            self.vision_activity_lbl.setText(summary)

    def toggle_feed_page(self) -> None:
        self.command_shortcut_requested.emit("get_information")

    def load_messages(self, messages: list[dict[str, str]], show_banner: bool = False) -> None:
        last_assistant = ""
        for msg in messages:
            if msg["role"] == "assistant":
                last_assistant = msg["content"]
        if show_banner and last_assistant:
            self.current_response_label.setText(last_assistant[:260])
            self.response_banner.setVisible(True)
        else:
            self.current_response_label.setText("")
            self.response_banner.setVisible(False)

    def append_message(self, role: str, content: str, tools: list[str] | None = None) -> None:
        if role == "assistant":
            self.current_response_label.setText(content)
            self.response_banner.setVisible(bool(content.strip()))

    def _on_send_clicked(self) -> None:
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self.send_requested.emit(text)
