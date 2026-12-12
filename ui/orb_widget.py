"""Rocket hologram with phoneme Viseme lip-sync, natural expressions, and 6-state cinematic lighting."""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from core.config import get_bundle_root


class AssistantOrbWidget(QWidget):
    """Cached Rocket hologram with realistic mouth/eye/brow expressions and 6-state halo lighting."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(460, 440)
        self._state = "Idle"
        self._phase = 0.0
        self._audio_level = 0.0
        self._primary = QColor("#FF1028")
        self._secondary = QColor("#0088FF")

        avatar_path = get_bundle_root() / "ui" / "assets" / "rocket_avatar.png"
        self._avatar_pixmap = QPixmap(str(avatar_path)) if avatar_path.exists() else QPixmap()

        self._stage_cache: QPixmap | None = None
        self._stage_cache_key: tuple[int, int, float, float, str, str] | None = None

        # Tiny feathered facial feature patches (cropped tightly -> negligible RAM)
        self._jaw_pix: QPixmap | None = None
        self._jaw_norm_rect: QRectF = QRectF()
        self._cheek_l_pix: QPixmap | None = None
        self._cheek_l_rect: QRectF = QRectF()
        self._cheek_r_pix: QPixmap | None = None
        self._cheek_r_rect: QRectF = QRectF()
        self._brow_l_pix: QPixmap | None = None
        self._brow_l_rect: QRectF = QRectF()
        self._brow_r_pix: QPixmap | None = None
        self._brow_r_rect: QRectF = QRectF()

        # Real-time phoneme Viseme state (smoothly interpolated)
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

        # Natural blink & micro-expression state
        now_t = time.monotonic()
        self._next_blink_at = now_t + random.uniform(2.8, 5.2)
        self._blink_started_at = 0.0
        self._blink = 0.0
        self._brow_l_dy = 0.0
        self._brow_r_dy = 0.0
        self._gaze_dx = 0.0
        self._gaze_dy = 0.0

        # Smooth lighting state cross-fade & execution wave burst
        self._light_energy = 0.25
        self._exec_burst = 0.0
        self._error_pulse = 0.0
        self._quality = "balanced"

        # Pre-computed floating holographic particle seeds (static positions around perimeter)
        self._particle_seeds = [
            (-0.74, -0.45, 2.0, 0.0, True),
            (0.76, -0.42, 2.2, 1.3, False),
            (-0.84, 0.10, 1.8, 2.1, True),
            (0.86, 0.08, 2.0, 3.0, False),
            (-0.62, 0.56, 1.9, 0.8, True),
            (0.60, 0.58, 1.9, 2.6, False),
            (-0.34, 0.78, 1.6, 1.7, False),
            (0.36, 0.78, 1.6, 4.1, True),
            (-0.18, -0.82, 1.8, 3.5, False),
            (0.22, -0.82, 1.8, 5.0, True),
            (-0.92, -0.22, 1.5, 1.1, True),
            (0.92, -0.20, 1.5, 2.4, False),
            (-0.50, 0.72, 2.1, 4.6, False),
            (0.52, 0.72, 2.1, 0.4, True),
            (-0.46, -0.68, 1.7, 2.9, True),
            (0.48, -0.68, 1.7, 5.5, False),
        ]

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._apply_timer_interval()

    def _apply_timer_interval(self) -> None:
        if not self.isVisible():
            return
        if self._quality == "low":
            interval = 48 if self._state == "Speaking" else 75
        elif self._quality == "high":
            interval = 24 if self._state == "Speaking" else 32
        else:
            interval = 30 if self._state == "Speaking" else 44
        self._timer.start(interval)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_timer_interval()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def set_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        if q != self._quality:
            self._quality = q
            self._stage_cache_key = None
            self._apply_timer_interval()
            self.update()

    def set_theme_colors(self, primary_hex: str, secondary_hex: str) -> None:
        self._primary = QColor(primary_hex)
        self._secondary = QColor(secondary_hex)
        self._stage_cache_key = None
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

    def set_speech_mouth(self, openness: float, energy: float) -> None:
        """Backward-compatible 2-arg mouth update."""
        self.set_speech_viseme(openness, 0.0, 0.25 if openness > 0.2 else 0.0, 0.0, energy)

    def set_speech_viseme(
        self,
        open_y: float,
        spread_x: float,
        teeth: float,
        pressed: float,
        energy: float,
    ) -> None:
        """Update phoneme Viseme targets (A/E/I/O/U, teeth, M/B/P lip press, neutral)."""
        self._mouth_target = max(0.0, min(1.0, float(open_y)))
        self._spread_target = max(-1.0, min(1.0, float(spread_x)))
        self._teeth_target = max(0.0, min(1.0, float(teeth)))
        self._pressed_target = max(0.0, min(1.0, float(pressed)))
        self._speech_energy_target = max(0.0, min(1.0, float(energy)))
        self._last_viseme_at = time.monotonic()

    def _tick(self) -> None:
        now = time.monotonic()

        # 1. Natural asymmetric blink scheduling (every 3.2 - 6.0s, ~135ms blink curve)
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

        # 2. Smooth Viseme lip interpolation during Speaking
        if self._state == "Speaking":
            step = 0.22
            if (now - self._last_viseme_at) <= 0.32:
                mt = self._mouth_target
                st = self._spread_target
                tt = self._teeth_target
                pt = self._pressed_target
                et = self._speech_energy_target
            else:
                mt = 0.14 + 0.62 * abs(math.sin(self._phase * 2.5)) * (0.65 + 0.35 * math.cos(self._phase * 3.8))
                st = 0.25 * math.sin(self._phase * 1.9)
                tt = 0.45 if mt > 0.25 else 0.1
                pt = 0.0
                et = 0.45 + 0.48 * mt
            self._mouth_open += (mt - self._mouth_open) * 0.72
            self._spread_x += (st - self._spread_x) * 0.65
            self._teeth += (tt - self._teeth) * 0.68
            self._pressed += (pt - self._pressed) * 0.70
            self._speech_energy += (et - self._speech_energy) * 0.55
            target_light = 0.65 + 0.35 * self._speech_energy
        else:
            self._mouth_open *= 0.55
            self._spread_x *= 0.55
            self._teeth *= 0.55
            self._pressed *= 0.55
            self._speech_energy *= 0.55
            if self._mouth_open < 0.01:
                self._mouth_open = 0.0
            if abs(self._spread_x) < 0.01:
                self._spread_x = 0.0

            if self._state == "Listening":
                step = 0.13 + self._audio_level * 0.08
                target_light = 0.58 + self._audio_level * 0.42
            elif self._state == "Thinking":
                step = 0.15
                target_light = 0.62
            elif self._state == "Executing":
                step = 0.18
                target_light = 0.85
            elif self._state == "Error":
                step = 0.12
                target_light = 0.72
            else:
                step = 0.055
                target_light = 0.32

        # 3. Expressive eyebrow & eye-focus transitions
        if self._state == "Thinking":
            tgt_bl, tgt_br = -2.2, 0.6
            tgt_gx, tgt_gy = -1.6, -1.2
        elif self._state == "Speaking":
            tgt_bl = -1.3 * max(self._speech_energy, 0.3)
            tgt_br = -0.8 * max(self._speech_energy, 0.3)
            tgt_gx, tgt_gy = 0.0, 0.0
        elif self._state == "Listening":
            tgt_bl, tgt_br = -0.9, -0.9
            tgt_gx, tgt_gy = 0.0, 0.0
        elif self._state == "Error":
            tgt_bl, tgt_br = 1.9, 1.9
            tgt_gx, tgt_gy = 0.0, 0.4
        else:
            tgt_bl, tgt_br = 0.0, 0.0
            tgt_gx, tgt_gy = 0.0, 0.0

        self._brow_l_dy += (tgt_bl - self._brow_l_dy) * 0.25
        self._brow_r_dy += (tgt_br - self._brow_r_dy) * 0.25
        self._gaze_dx += (tgt_gx - self._gaze_dx) * 0.22
        self._gaze_dy += (tgt_gy - self._gaze_dy) * 0.22

        # 4. Lighting energy & burst decay
        self._light_energy += (target_light - self._light_energy) * 0.20
        if self._exec_burst > 0.0:
            self._exec_burst = max(0.0, self._exec_burst - 0.05)
        if self._error_pulse > 0.0:
            self._error_pulse = max(0.0, self._error_pulse - 0.04)

        self._phase = (self._phase + step) % (200.0 * math.pi)
        self.update()

    def _window_center_x(self, fallback_w: float) -> float:
        win = self.window()
        if win is not None and win.width() > 0:
            local_pt = self.mapFrom(win, QPoint(int(round(win.width() * 0.50)), 0))
            return float(local_pt.x())
        return fallback_w * 0.50

    @staticmethod
    def _extract_feathered_patch(
        scaled: QPixmap,
        px_size: int,
        dpr: float,
        u0: float,
        v0: float,
        uw: float,
        vh: float,
        solid_r: float = 0.55,
    ) -> tuple[QPixmap, QRectF]:
        x0 = max(0, int(u0 * px_size))
        y0 = max(0, int(v0 * px_size))
        pw = max(6, int(uw * px_size))
        ph = max(6, int(vh * px_size))
        crop = scaled.copy(x0, y0, pw, ph)
        crop.setDevicePixelRatio(dpr)

        mask = QPixmap(crop.size())
        mask.setDevicePixelRatio(dpr)
        mask.fill(Qt.transparent)
        mp = QPainter(mask)
        mp.setRenderHint(QPainter.Antialiasing)
        mp.setPen(Qt.NoPen)
        mp.save()
        mp.translate(pw * 0.50, ph * 0.50)
        mp.scale(1.0, ph / max(1.0, float(pw)))
        rg = QRadialGradient(QPointF(0.0, 0.0), pw * 0.48)
        rg.setColorAt(0.0, QColor(0, 0, 0, 255))
        rg.setColorAt(solid_r, QColor(0, 0, 0, 255))
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        mp.setBrush(rg)
        mp.drawEllipse(QPointF(0.0, 0.0), pw * 0.48, pw * 0.48)
        mp.restore()
        mp.end()

        cp = QPainter(crop)
        cp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        cp.drawPixmap(0, 0, mask)
        cp.end()

        norm_rect = QRectF((u0 - 0.5) * 2.0, (v0 - 0.5) * 2.0, uw * 2.0, vh * 2.0)
        return crop, norm_rect

    def _rebuild_stage_cache(self, width: int, height: int, dpr: float, cx: float) -> None:
        """Cache heavy static glows, cone, Rocket avatar, rim base & nameplate into one QPixmap."""
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        w, h = float(width), float(height)
        cy = h * 0.45
        halo_r = min(h * 0.46, w * 0.45, 250.0)

        # 1. Soft crimson (left) & cobalt-blue (right) ambient radial bloom
        max_bloom_r = min(cx - 4.0, w - cx - 4.0, halo_r * 1.15)
        if max_bloom_r > 40.0:
            bloom_l = QRadialGradient(QPointF(cx - halo_r * 0.25, cy), max_bloom_r)
            bloom_l.setColorAt(0.0, QColor(255, 14, 38, 105))
            bloom_l.setColorAt(0.55, QColor(220, 8, 30, 34))
            bloom_l.setColorAt(1.0, QColor(220, 8, 30, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(bloom_l)
            p.drawEllipse(QPointF(cx - halo_r * 0.25, cy), max_bloom_r, max_bloom_r)

            bloom_r = QRadialGradient(QPointF(cx + halo_r * 0.25, cy), max_bloom_r)
            bloom_r.setColorAt(0.0, QColor(0, 145, 255, 105))
            bloom_r.setColorAt(0.55, QColor(0, 100, 255, 34))
            bloom_r.setColorAt(1.0, QColor(0, 100, 255, 0))
            p.setBrush(bloom_r)
            p.drawEllipse(QPointF(cx + halo_r * 0.25, cy), max_bloom_r, max_bloom_r)

        # 2. Holographic Projection Grid Cone
        podium_y = h - 44.0
        beam_top_y = cy + halo_r * 0.50
        beam_top_half_w = halo_r * 0.72
        beam_bot_half_w = halo_r * 0.28
        cone = QPolygonF(
            [
                QPointF(cx - beam_top_half_w, beam_top_y),
                QPointF(cx + beam_top_half_w, beam_top_y),
                QPointF(cx + beam_bot_half_w, podium_y),
                QPointF(cx - beam_bot_half_w, podium_y),
            ]
        )
        cone_grad = QLinearGradient(cx, beam_top_y, cx, podium_y)
        cone_grad.setColorAt(0.0, QColor(0, 180, 255, 6))
        cone_grad.setColorAt(0.45, QColor(0, 160, 255, 40))
        cone_grad.setColorAt(0.82, QColor(255, 30, 62, 105))
        cone_grad.setColorAt(1.0, QColor(255, 230, 238, 190))
        p.setBrush(cone_grad)
        p.setPen(Qt.NoPen)
        p.drawPolygon(cone)

        for i in range(-6, 7):
            frac = i / 6.0
            tx = cx + frac * beam_top_half_w * 0.92
            bx = cx + frac * beam_bot_half_w * 0.92
            ray_col = QColor(255, 45, 75, 85) if frac < 0 else QColor(0, 210, 255, 95)
            p.setPen(QPen(ray_col, 1.0))
            p.drawLine(QPointF(tx, beam_top_y + 12), QPointF(bx, podium_y))

        for row_f in (0.35, 0.55, 0.75, 0.90):
            yy = beam_top_y + (podium_y - beam_top_y) * row_f
            hw = beam_top_half_w + (beam_bot_half_w - beam_top_half_w) * row_f
            line_g = QLinearGradient(cx - hw, yy, cx + hw, yy)
            line_g.setColorAt(0.0, QColor(255, 30, 62, 0))
            line_g.setColorAt(0.35, QColor(255, 60, 90, 110))
            line_g.setColorAt(0.50, QColor(255, 255, 255, 130))
            line_g.setColorAt(0.65, QColor(0, 220, 255, 110))
            line_g.setColorAt(1.0, QColor(0, 220, 255, 0))
            p.setPen(QPen(line_g, 1.0))
            p.drawLine(QPointF(cx - hw, yy), QPointF(cx + hw, yy))

        # 3. Stationary Rocket Hologram + tiny tight facial patches (jaw, cheeks, eyebrows)
        if not self._avatar_pixmap.isNull():
            px_size = max(16, int(round(halo_r * 2.0 * dpr)))
            scaled = self._avatar_pixmap.scaled(px_size, px_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            target_rect = QRectF(cx - halo_r, cy - halo_r, halo_r * 2.0, halo_r * 2.0)
            p.drawPixmap(target_rect, scaled, QRectF(scaled.rect()))

            self._jaw_pix, self._jaw_norm_rect = self._extract_feathered_patch(
                scaled, px_size, dpr, 0.432, 0.625, 0.130, 0.062, solid_r=0.52
            )
            self._cheek_l_pix, self._cheek_l_rect = self._extract_feathered_patch(
                scaled, px_size, dpr, 0.415, 0.585, 0.055, 0.045, solid_r=0.45
            )
            self._cheek_r_pix, self._cheek_r_rect = self._extract_feathered_patch(
                scaled, px_size, dpr, 0.530, 0.585, 0.055, 0.045, solid_r=0.45
            )
            self._brow_l_pix, self._brow_l_rect = self._extract_feathered_patch(
                scaled, px_size, dpr, 0.395, 0.485, 0.062, 0.032, solid_r=0.50
            )
            self._brow_r_pix, self._brow_r_rect = self._extract_feathered_patch(
                scaled, px_size, dpr, 0.548, 0.480, 0.064, 0.032, solid_r=0.50
            )

        # 4. Pre-baked static rim flares & highlights
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)
        for r_mult, start_deg, span_deg, neon_c, white_c in [
            (0.86, 126, 62, QColor(255, 18, 44), QColor(255, 225, 232)),
            (0.86, 205, 42, QColor(255, 16, 40), QColor(255, 195, 205)),
            (0.86, -42, 68, QColor(0, 175, 255), QColor(215, 250, 255)),
            (0.86, 38, 36, QColor(0, 130, 255), QColor(180, 235, 255)),
        ]:
            rr = halo_r * r_mult
            r_rect = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
            glow_c = QColor(neon_c)
            glow_c.setAlpha(42)
            p.setPen(QPen(glow_c, 11.0, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, start_deg * 16, span_deg * 16)
            mid_c = QColor(neon_c)
            mid_c.setAlpha(130)
            p.setPen(QPen(mid_c, 3.6, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, start_deg * 16, span_deg * 16)
            hot_c = QColor(white_c)
            hot_c.setAlpha(185)
            p.setPen(QPen(hot_c, 1.2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, (start_deg + span_deg // 5) * 16, int(span_deg * 0.6) * 16)
        p.restore()

        # 5. Skewed "/ ROCKET ///" holographic nameplate
        plate_y = cy + halo_r * 0.52
        plate_w = min(296.0, w * 0.60)
        plate_h = 34.0
        plate = QPolygonF(
            [
                QPointF(cx - plate_w / 2 + 16, plate_y),
                QPointF(cx + plate_w / 2, plate_y),
                QPointF(cx + plate_w / 2 - 16, plate_y + plate_h),
                QPointF(cx - plate_w / 2, plate_y + plate_h),
            ]
        )
        p.setBrush(QColor(3, 7, 16, 232))
        p.setPen(QPen(QColor(0, 215, 255, 195), 1.5))
        p.drawPolygon(plate)

        p.setPen(QPen(QColor("#FF1430"), 3.8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx - plate_w * 0.37, plate_y + 26), QPointF(cx - plate_w * 0.32, plate_y + 8))
        p.drawLine(QPointF(cx + plate_w * 0.25, plate_y + 26), QPointF(cx + plate_w * 0.30, plate_y + 8))
        p.drawLine(QPointF(cx + plate_w * 0.31, plate_y + 26), QPointF(cx + plate_w * 0.36, plate_y + 8))
        p.drawLine(QPointF(cx + plate_w * 0.37, plate_y + 26), QPointF(cx + plate_w * 0.42, plate_y + 8))

        p.setPen(QColor("#F4FAFF"))
        font = p.font()
        font.setPointSize(16)
        font.setBold(True)
        font.setItalic(True)
        p.setFont(font)
        p.drawText(QRectF(cx - 88, plate_y, 176, plate_h), Qt.AlignCenter, "ROCKET")

        p.end()
        self._stage_cache = pix
        self._stage_cache_key = (width, height, dpr, round(cx, 1), self._primary.name(), self._secondary.name())

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = float(self.width()), float(self.height())
        cx = self._window_center_x(w)
        cy = h * 0.45
        halo_r = min(h * 0.46, w * 0.45, 250.0)
        dpr = float(self.devicePixelRatioF())

        cache_key = (self.width(), self.height(), dpr, round(cx, 1), self._primary.name(), self._secondary.name())
        if self._stage_cache is None or self._stage_cache_key != cache_key:
            self._rebuild_stage_cache(self.width(), self.height(), dpr, cx)

        # 1. Blit cached static Rocket stage
        if self._stage_cache is not None:
            p.drawPixmap(0, 0, self._stage_cache)

        # 2. Animated 6-State Cinematic Lighting AROUND Rocket (never covering his face)
        self._paint_state_lighting(p, cx, cy, halo_r, h)

        # 3. Natural Facial Expressions: Cheeks, Eyebrows, Eye Blinks & Gaze, Phoneme Mouth & Jaw
        self._paint_face_expressions(p, cx, cy, halo_r)

        # 4. Crisp crimson voice waveform equalizer
        plate_y = cy + halo_r * 0.52
        wave_y = plate_y + 34.0 + 21.0
        bars = 56
        bar_spacing = min(5.0, (w * 0.68) / bars)
        start_x = cx - ((bars - 1) * bar_spacing) / 2.0

        p.setPen(QPen(QColor(255, 42, 68, 220), 1.4))
        p.drawLine(QPointF(start_x - 16, wave_y), QPointF(start_x + (bars - 1) * bar_spacing + 16, wave_y))

        if self._state == "Listening":
            energy = 0.38 + self._audio_level * 1.25
        elif self._state == "Speaking":
            energy = 0.65 + 0.78 * max(self._speech_energy, self._mouth_open)
        elif self._state in ("Thinking", "Executing"):
            energy = 0.62
        else:
            energy = 0.36

        for i in range(bars):
            dist_center = 1.0 - abs(i - (bars - 1) / 2.0) / ((bars - 1) / 2.0)
            env = 0.05 + 0.95 * (dist_center ** 1.9)
            mod = abs(math.sin(self._phase * 3.1 + i * 0.62 + 0.4))
            half_h = max(1.5, (2.5 + 21.0 * energy * mod) * env)
            bx = start_x + i * bar_spacing
            p.setPen(QPen(QColor("#FF1430"), 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(bx, wave_y - half_h), QPointF(bx, wave_y + half_h))

    def _paint_state_lighting(self, p: QPainter, cx: float, cy: float, halo_r: float, h: float) -> None:
        """Draw lightweight animated rim pulses, holographic rings, energy waves, and floating particles."""
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)

        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.8)
        le = self._light_energy

        # Outer circular holographic ring arcs (strictly outside Rocket's face, >= 0.89*halo_r)
        p.setBrush(Qt.NoBrush)
        deg_cw = int((self._phase * 26.0) % 360.0)
        deg_ccw = int((-self._phase * 32.0) % 360.0)

        if self._state == "Listening":
            blue_a = int(130 + 110 * (0.4 + 0.6 * max(pulse, self._audio_level)))
            red_a = 65
        elif self._state == "Speaking":
            blue_a = int(115 + 115 * self._speech_energy)
            red_a = int(125 + 115 * max(self._speech_energy, self._mouth_open))
        elif self._state == "Thinking":
            blue_a = int(90 + 120 * pulse)
            red_a = int(90 + 120 * (1.0 - pulse))
        elif self._state == "Error":
            blue_a = 45
            red_a = int(145 + 95 * pulse)
        else:
            blue_a = int(75 + 45 * pulse)
            red_a = int(50 + 35 * (1.0 - pulse))

        for r_mult, start_d, span_d, col, pw in [
            (0.90, deg_cw, 52, QColor(0, 225, 255, blue_a), 2.6),
            (0.90, (deg_cw + 180) % 360, 48, QColor(255, 28, 60, red_a), 2.6),
            (0.96, deg_ccw, 36, QColor(0, 175, 255, int(blue_a * 0.78)), 1.8),
            (0.96, (deg_ccw + 180) % 360, 36, QColor(255, 55, 85, int(red_a * 0.78)), 1.8),
        ]:
            rr = halo_r * r_mult
            r_rect = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
            p.setPen(QPen(col, pw, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, start_d * 16, span_d * 16)

        # Listening expanding blue wave OR Executing/Error burst ring around Rocket
        if self._state == "Listening":
            wave_prog = (self._phase * 0.25) % 1.0
            wr = halo_r * (0.85 + 0.16 * wave_prog)
            wa = int((1.0 - wave_prog) * (95 + 110 * max(0.3, self._audio_level)))
            p.setPen(QPen(QColor(0, 229, 255, wa), 2.2))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._exec_burst > 0.02:
            wr = halo_r * (0.86 + 0.18 * (1.0 - self._exec_burst))
            wa = int(self._exec_burst * 210)
            p.setPen(QPen(QColor(0, 240, 255, wa), 3.0))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
            p.setPen(QPen(QColor(255, 36, 72, int(wa * 0.8)), 1.8))
            p.drawEllipse(QPointF(cx, cy), wr * 0.94, wr * 0.94)
        elif self._state == "Error" or self._error_pulse > 0.05:
            ea = int(max(0.4 if self._state == "Error" else 0.0, self._error_pulse) * 175)
            p.setPen(QPen(QColor(255, 52, 42, ea), 2.6))
            p.drawEllipse(QPointF(cx, cy), halo_r * 0.92, halo_r * 0.92)

        # Subtle cone volumetric pulse synchronized with Speaking/Executing (skipped in Low mode)
        if self._quality != "low" and le > 0.35:
            podium_y = h - 44.0
            sweep_f = 1.0 - ((self._phase * 0.20) % 1.0)
            sy = cy + halo_r * 0.50 + (podium_y - (cy + halo_r * 0.50)) * sweep_f
            shw = halo_r * (0.70 - 0.42 * sweep_f)
            sa = int(75 * le)
            p.setPen(QPen(QColor(0, 225, 255, sa), 1.8))
            p.drawLine(QPointF(cx - shw, sy), QPointF(cx + shw, sy))

        # Dynamic crimson/cyan silhouette rim glow hugging ears & shoulders (strictly outside face)
        if self._quality != "low":
            rim_l = QRectF(cx - halo_r * 0.55, cy - halo_r * 0.50, halo_r * 1.10, halo_r * 1.04)
            p.setPen(QPen(QColor(255, 28, 58, int(45 + 65 * le)), 4.5, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(rim_l, 138 * 16, 62 * 16)
            p.setPen(QPen(QColor(0, 220, 255, int(45 + 65 * le)), 4.5, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(rim_l, -20 * 16, 62 * 16)

        # Floating glowing particles drifting around perimeter (scaled by quality preset)
        p.setPen(Qt.NoPen)
        p_limit = 5 if self._quality == "low" else (11 if self._quality == "balanced" else len(self._particle_seeds))
        for sx_f, sy_f, sr, seed, is_red in self._particle_seeds[:p_limit]:
            rise = ((self._phase * 0.045 + seed * 0.17) % 0.16) - 0.08
            sway = math.sin(self._phase * 0.65 + seed) * 4.5
            px = cx + sx_f * halo_r + sway
            py = cy + (sy_f - rise) * halo_r
            twinkle = 0.55 + 0.45 * math.sin(self._phase * 1.4 + seed)
            base_c = QColor(255, 42, 72, int(190 * twinkle * le + 45)) if is_red else QColor(0, 228, 255, int(200 * twinkle * le + 55))
            p.setBrush(base_c)
            p.drawEllipse(QPointF(px, py), sr * 1.8, sr * 1.8)
            p.setBrush(QColor(255, 255, 255, int(185 * twinkle)))
            p.drawEllipse(QPointF(px, py), sr * 0.75, sr * 0.75)

        p.restore()

    def _paint_face_expressions(self, p: QPainter, cx: float, cy: float, halo_r: float) -> None:
        """Render realistic eye blinks, gaze glints, brow motion, cheeks & phoneme mouth shapes."""
        # A. Eyebrow expressions
        for brow_pix, brow_rect, dy in [
            (self._brow_l_pix, self._brow_l_rect, self._brow_l_dy),
            (self._brow_r_pix, self._brow_r_rect, self._brow_r_dy),
        ]:
            if brow_pix is not None and abs(dy) > 0.15:
                br = QRectF(
                    cx + brow_rect.x() * halo_r,
                    cy + brow_rect.y() * halo_r + dy,
                    brow_rect.width() * halo_r,
                    brow_rect.height() * halo_r,
                )
                p.drawPixmap(br, brow_pix, QRectF(brow_pix.rect()))

        # B. Subtle cheek coupling with wide/open Viseme speech
        cheek_dx = self._spread_x * 1.6
        cheek_dy = -self._mouth_open * 1.2 - max(0.0, self._spread_x) * 1.1
        if abs(cheek_dx) > 0.15 or abs(cheek_dy) > 0.15:
            if self._cheek_l_pix is not None:
                clr = QRectF(
                    cx + self._cheek_l_rect.x() * halo_r - cheek_dx,
                    cy + self._cheek_l_rect.y() * halo_r + cheek_dy,
                    self._cheek_l_rect.width() * halo_r,
                    self._cheek_l_rect.height() * halo_r,
                )
                p.drawPixmap(clr, self._cheek_l_pix, QRectF(self._cheek_l_pix.rect()))
            if self._cheek_r_pix is not None:
                crr = QRectF(
                    cx + self._cheek_r_rect.x() * halo_r + cheek_dx,
                    cy + self._cheek_r_rect.y() * halo_r + cheek_dy,
                    self._cheek_r_rect.width() * halo_r,
                    self._cheek_r_rect.height() * halo_r,
                )
                p.drawPixmap(crr, self._cheek_r_pix, QRectF(self._cheek_r_pix.rect()))

        # C. Eye blinking & subtle gaze focus glint (Left eye: 0.433, 0.536 | Right eye: 0.577, 0.534)
        eye_centers = [
            (cx + (0.433 - 0.5) * 2.0 * halo_r, cy + (0.536 - 0.5) * 2.0 * halo_r),
            (cx + (0.577 - 0.5) * 2.0 * halo_r, cy + (0.534 - 0.5) * 2.0 * halo_r),
        ]
        eye_rx = halo_r * 0.036
        eye_ry = halo_r * 0.024

        if self._blink > 0.04:
            p.setPen(Qt.NoPen)
            lid_col = QColor(12, 14, 22, int(235 * min(1.0, self._blink * 1.15)))
            for ex, ey in eye_centers:
                lid_h = eye_ry * 1.9 * self._blink
                p.setBrush(lid_col)
                p.drawEllipse(QPointF(ex, ey - eye_ry * 0.2), eye_rx * 1.15, max(1.5, lid_h))
                p.setPen(QPen(QColor(35, 42, 58, int(190 * self._blink)), 1.2))
                p.drawArc(
                    QRectF(ex - eye_rx, ey - eye_ry * 0.4, eye_rx * 2.0, max(2.0, lid_h * 1.2)),
                    180 * 16,
                    180 * 16,
                )
                p.setPen(Qt.NoPen)
        else:
            # Subtle live crimson-white eye focus reflection when active
            glint_alpha = 140 if self._state in ("Listening", "Speaking", "Thinking") else 70
            p.setPen(Qt.NoPen)
            for ex, ey in eye_centers:
                gx = ex + self._gaze_dx
                gy = ey + self._gaze_dy
                p.setBrush(QColor(255, 65, 85, int(glint_alpha * 0.55)))
                p.drawEllipse(QPointF(gx, gy), halo_r * 0.011, halo_r * 0.011)
                p.setBrush(QColor(255, 235, 240, glint_alpha))
                p.drawEllipse(QPointF(gx - halo_r * 0.004, gy - halo_r * 0.004), halo_r * 0.0045, halo_r * 0.0045)

        # C2. Metallic goggle lens specular sheen (balanced/high quality, subtle cyber reflection)
        if self._quality != "low":
            p.save()
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            goggle_sheen_a = int(38 + 42 * self._light_energy)
            for gx_n, gy_n, col in [
                (0.422, 0.392, QColor(255, 110, 130, goggle_sheen_a)),
                (0.576, 0.390, QColor(90, 232, 255, goggle_sheen_a)),
            ]:
                gx = cx + (gx_n - 0.5) * 2.0 * halo_r
                gy = cy + (gy_n - 0.5) * 2.0 * halo_r
                p.setPen(QPen(col, 1.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(gx - halo_r * 0.030, gy + halo_r * 0.012), QPointF(gx + halo_r * 0.018, gy - halo_r * 0.016))
            p.restore()

        # D. Phoneme-Driven Mouth Shapes (A/E/I/O/U, Teeth, Pressed M/B/P, Neutral)
        mx = cx - 0.008 * halo_r
        my = cy + 0.256 * halo_r
        open_y = self._mouth_open
        spread = self._spread_x
        teeth = self._teeth
        pressed = self._pressed

        if pressed > 0.20 and open_y < 0.14:
            # Closed M / B / P pressed lips seam
            p.setPen(QPen(QColor(8, 3, 6, int(195 * pressed)), 2.4, Qt.SolidLine, Qt.RoundCap))
            hw = halo_r * (0.042 * (1.0 + 0.12 * spread))
            p.drawLine(QPointF(mx - hw, my + 1.0), QPointF(mx + hw, my + 1.0))
        elif open_y > 0.02:
            # Restrained natural jaw vertical drop + O/U vs E/I horizontal shaping
            jaw_drop = open_y * halo_r * 0.046
            cav_rx = halo_r * max(0.024, 0.042 * (1.0 + 0.34 * spread))
            cav_ry = max(1.8, jaw_drop * 0.72)

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(16, 4, 8, 248))
            p.drawEllipse(QPointF(mx, my + jaw_drop * 0.34), cav_rx, cav_ry)

            # Upper teeth row visible for S, Z, F, V, TH, SH, E, I
            if teeth > 0.24 and open_y > 0.12:
                tooth_w = cav_rx * 1.25
                tooth_h = max(1.5, min(cav_ry * 0.55, halo_r * 0.012 * teeth))
                p.setBrush(QColor(235, 240, 248, int(205 * min(1.0, teeth))))
                p.drawRoundedRect(
                    QRectF(mx - tooth_w * 0.5, my + jaw_drop * 0.06, tooth_w, tooth_h),
                    2.0,
                    2.0,
                )

            # Subtle inner tongue warmth on wide A / O vowels
            if open_y > 0.32:
                p.setBrush(QColor(168, 44, 66, int(115 * open_y)))
                p.drawEllipse(QPointF(mx, my + jaw_drop * 0.58), cav_rx * 0.55, cav_ry * 0.38)

            # Subtle shaded lower lip edge & real feathered chin fur patch shifting cleanly
            if self._jaw_pix is not None:
                jr = QRectF(
                    cx + self._jaw_norm_rect.x() * halo_r,
                    cy + self._jaw_norm_rect.y() * halo_r + jaw_drop,
                    self._jaw_norm_rect.width() * halo_r,
                    self._jaw_norm_rect.height() * halo_r,
                )
                p.drawPixmap(jr, self._jaw_pix, QRectF(self._jaw_pix.rect()))
