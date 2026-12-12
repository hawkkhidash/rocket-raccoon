"""Cached Rocket hologram with crisp mouth-only SAPI Viseme lip-sync and ultra-low RAM/CPU overhead."""

from __future__ import annotations

import math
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
    """Dead-center Rocket hologram: static cached stage + fast mouth-only lip-sync & waveform."""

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
        self._jaw_pix: QPixmap | None = None
        self._jaw_norm_rect: QRectF = QRectF()

        self._mouth_target = 0.0
        self._mouth_open = 0.0
        self._speech_energy_target = 0.0
        self._speech_energy = 0.0
        self._last_viseme_at = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        # Idle uses 0% CPU (timer stopped until Listening/Thinking/Speaking)

    def set_theme_colors(self, primary_hex: str, secondary_hex: str) -> None:
        self._primary = QColor(primary_hex)
        self._secondary = QColor(secondary_hex)
        self._stage_cache_key = None
        self.update()

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            if state == "Idle":
                self._timer.stop()
                self._mouth_target = 0.0
                self._mouth_open = 0.0
                self._speech_energy_target = 0.0
                self._speech_energy = 0.0
            elif state == "Speaking":
                self._timer.start(33)
            else:
                self._mouth_target = 0.0
                self._mouth_open = 0.0
                self._speech_energy_target = 0.0
                self._speech_energy = 0.0
                self._timer.start(50)
            self.update()

    def set_audio_level(self, level: float) -> None:
        self._audio_level = max(0.0, min(1.0, float(level)))
        if self._state == "Listening":
            self.update()

    def set_speech_mouth(self, openness: float, energy: float) -> None:
        """Update real-time target mouth aperture directly from Windows SAPI Visemes."""
        self._mouth_target = max(0.0, min(1.0, float(openness)))
        self._speech_energy_target = max(0.0, min(1.0, float(energy)))
        self._last_viseme_at = time.monotonic()
        if self._state == "Speaking":
            # Snap swiftly toward live phoneme without sluggish damping
            self._mouth_open += (self._mouth_target - self._mouth_open) * 0.85
            self._speech_energy += (self._speech_energy_target - self._speech_energy) * 0.65
            self.update()

    def _tick(self) -> None:
        if self._state == "Speaking":
            step = 0.28
            if (time.monotonic() - self._last_viseme_at) <= 0.35:
                m_target = self._mouth_target
                e_target = self._speech_energy_target
            else:
                # Smooth syllable cadence fallback if a voice omits Viseme events
                m_target = 0.15 + 0.68 * abs(math.sin(self._phase * 2.7)) * (0.65 + 0.35 * math.cos(self._phase * 4.1))
                e_target = 0.45 + 0.50 * m_target
            self._mouth_open += (m_target - self._mouth_open) * 0.82
            self._speech_energy += (e_target - self._speech_energy) * 0.60
        else:
            self._mouth_open = 0.0
            self._speech_energy = 0.0
            step = 0.20 if self._state in ("Thinking", "Executing") else (0.16 + self._audio_level * 0.10)
        self._phase = (self._phase + step) % (200.0 * math.pi)
        self.update()

    def _window_center_x(self, fallback_w: float) -> float:
        win = self.window()
        if win is not None and win.width() > 0:
            local_pt = self.mapFrom(win, QPoint(int(round(win.width() * 0.50)), 0))
            return float(local_pt.x())
        return fallback_w * 0.50

    def _rebuild_stage_cache(self, width: int, height: int, dpr: float, cx: float) -> None:
        """Render the entire static Rocket hologram, rim highlights, cone & nameplate once."""
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        w, h = float(width), float(height)
        cy = h * 0.45
        halo_r = min(h * 0.46, w * 0.45, 250.0)

        # 1. Contrast crimson (left) & cobalt-blue (right) ambient hologram glow
        max_bloom_r = min(cx - 4.0, w - cx - 4.0, halo_r * 1.15)
        if max_bloom_r > 40.0:
            bloom_l = QRadialGradient(QPointF(cx - halo_r * 0.25, cy), max_bloom_r)
            bloom_l.setColorAt(0.0, QColor(255, 14, 38, 115))
            bloom_l.setColorAt(0.55, QColor(220, 8, 30, 38))
            bloom_l.setColorAt(1.0, QColor(220, 8, 30, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(bloom_l)
            p.drawEllipse(QPointF(cx - halo_r * 0.25, cy), max_bloom_r, max_bloom_r)

            bloom_r = QRadialGradient(QPointF(cx + halo_r * 0.25, cy), max_bloom_r)
            bloom_r.setColorAt(0.0, QColor(0, 145, 255, 110))
            bloom_r.setColorAt(0.55, QColor(0, 100, 255, 36))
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
        cone_grad.setColorAt(0.45, QColor(0, 160, 255, 42))
        cone_grad.setColorAt(0.82, QColor(255, 30, 62, 110))
        cone_grad.setColorAt(1.0, QColor(255, 230, 238, 195))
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

        # 3. Stationary Rocket Hologram + tiny cropped lower-jaw patch (~70x34 px, ultra-low RAM!)
        if not self._avatar_pixmap.isNull():
            px_size = max(16, int(round(halo_r * 2.0 * dpr)))
            scaled = self._avatar_pixmap.scaled(px_size, px_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            target_rect = QRectF(cx - halo_r, cy - halo_r, halo_r * 2.0, halo_r * 2.0)
            p.drawPixmap(target_rect, scaled, QRectF(scaled.rect()))

            # Extract ONLY the small feathered lower jaw/chin patch (0.43..0.565 x, 0.625..0.688 y)
            jx0 = int(0.428 * px_size)
            jy0 = int(0.624 * px_size)
            jw = max(8, int(0.138 * px_size))
            jh = max(6, int(0.064 * px_size))
            jaw_crop = scaled.copy(jx0, jy0, jw, jh)
            jaw_crop.setDevicePixelRatio(dpr)

            mask = QPixmap(jaw_crop.size())
            mask.setDevicePixelRatio(dpr)
            mask.fill(Qt.transparent)
            mp = QPainter(mask)
            mp.setRenderHint(QPainter.Antialiasing)
            mp.setPen(Qt.NoPen)
            mp.save()
            mp.translate(jw * 0.50, jh * 0.48)
            mp.scale(1.0, jh / max(1.0, float(jw)))
            rg = QRadialGradient(QPointF(0.0, 0.0), jw * 0.48)
            rg.setColorAt(0.0, QColor(0, 0, 0, 255))
            rg.setColorAt(0.55, QColor(0, 0, 0, 255))
            rg.setColorAt(1.0, QColor(0, 0, 0, 0))
            mp.setBrush(rg)
            mp.drawEllipse(QPointF(0.0, 0.0), jw * 0.48, jw * 0.48)
            mp.restore()
            mp.end()

            jp = QPainter(jaw_crop)
            jp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            jp.drawPixmap(0, 0, mask)
            jp.end()

            self._jaw_pix = jaw_crop
            self._jaw_norm_rect = QRectF(
                (0.428 - 0.5) * 2.0,
                (0.624 - 0.5) * 2.0,
                0.138 * 2.0,
                0.064 * 2.0,
            )

        # 4. Pre-baked Long-Exposure Rim Streaks & Flares (zero runtime cost!)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)
        rim_specs = [
            (0.86, 126, 62, QColor(255, 18, 44), QColor(255, 225, 232)),
            (0.86, 205, 42, QColor(255, 16, 40), QColor(255, 195, 205)),
            (0.94, 145, 48, QColor(255, 24, 52), QColor(255, 210, 220)),
            (0.86, -42, 68, QColor(0, 175, 255), QColor(215, 250, 255)),
            (0.86, 38, 36, QColor(0, 130, 255), QColor(180, 235, 255)),
            (0.94, -22, 54, QColor(0, 210, 255), QColor(225, 252, 255)),
        ]
        for r_mult, start_deg, span_deg, neon_c, white_c in rim_specs:
            rr = halo_r * r_mult
            r_rect = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
            glow_c = QColor(neon_c)
            glow_c.setAlpha(45)
            p.setPen(QPen(glow_c, 12.0, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, start_deg * 16, span_deg * 16)
            mid_c = QColor(neon_c)
            mid_c.setAlpha(135)
            p.setPen(QPen(mid_c, 4.0, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, start_deg * 16, span_deg * 16)
            hot_c = QColor(white_c)
            hot_c.setAlpha(190)
            p.setPen(QPen(hot_c, 1.3, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, (start_deg + span_deg // 5) * 16, int(span_deg * 0.6) * 16)

        p.setPen(Qt.NoPen)
        for fx_f, fy_f, fcol, fr in [
            (-0.62, -0.58, QColor(255, 28, 56, 170), 46.0),
            (0.62, -0.56, QColor(0, 185, 255, 165), 46.0),
            (-0.88, 0.14, QColor(0, 225, 255, 185), 34.0),
            (0.88, 0.06, QColor(0, 225, 255, 185), 34.0),
        ]:
            fx = cx + fx_f * halo_r
            fy = cy + fy_f * halo_r
            fg = QRadialGradient(QPointF(fx, fy), fr)
            fg.setColorAt(0.0, QColor(255, 255, 255, 195))
            fg.setColorAt(0.28, fcol)
            f0 = QColor(fcol)
            f0.setAlpha(0)
            fg.setColorAt(1.0, f0)
            p.setBrush(fg)
            p.drawEllipse(QPointF(fx, fy), fr, fr * 0.68)
        p.restore()

        # Static glowing micro-sparks
        p.setPen(Qt.NoPen)
        for sx_f, sy_f, scol, sr in [
            (-0.62, 0.25, "#FF2A42", 2.2),
            (-0.48, 0.56, "#FF7084", 1.8),
            (-0.32, 0.72, "#FFFFFF", 1.5),
            (0.58, 0.22, "#00EAFF", 2.2),
            (0.45, 0.58, "#60D4FF", 1.8),
            (0.28, 0.74, "#FFFFFF", 1.5),
            (-0.18, 0.82, "#FF3850", 1.8),
            (0.20, 0.84, "#00EAFF", 1.8),
        ]:
            p.setBrush(QColor(scol))
            p.drawEllipse(QPointF(cx + sx_f * halo_r, cy + sy_f * halo_r), sr, sr)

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

        # 1. Blit pre-rendered static Rocket hologram & rings in 1 single draw call
        if self._stage_cache is not None:
            p.drawPixmap(0, 0, self._stage_cache)

        # 2. Mouth-ONLY Viseme animation (head, body, shoulders, rings stay 100% still!)
        mouth_open = self._mouth_open if self._state == "Speaking" else 0.0
        if mouth_open > 0.015:
            mx = cx - 0.008 * halo_r
            my = cy + 0.256 * halo_r
            jaw_drop = mouth_open * halo_r * 0.062
            cav_rx = halo_r * (0.044 + 0.010 * mouth_open)
            cav_ry = max(2.0, jaw_drop * 0.74)

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(18, 4, 8, 248))
            p.drawEllipse(QPointF(mx, my + jaw_drop * 0.36), cav_rx, cav_ry)
            if mouth_open > 0.25:
                p.setBrush(QColor(175, 45, 68, int(110 * mouth_open)))
                p.drawEllipse(QPointF(mx, my + jaw_drop * 0.60), cav_rx * 0.56, cav_ry * 0.40)

            if self._jaw_pix is not None:
                jr = QRectF(
                    cx + self._jaw_norm_rect.x() * halo_r,
                    cy + self._jaw_norm_rect.y() * halo_r + jaw_drop,
                    self._jaw_norm_rect.width() * halo_r,
                    self._jaw_norm_rect.height() * halo_r,
                )
                p.drawPixmap(jr, self._jaw_pix, QRectF(self._jaw_pix.rect()))

        # 3. Lightweight crimson waveform equalizer
        plate_y = cy + halo_r * 0.52
        wave_y = plate_y + 34.0 + 21.0
        bars = 56
        bar_spacing = min(5.0, (w * 0.68) / bars)
        start_x = cx - ((bars - 1) * bar_spacing) / 2.0

        p.setPen(QPen(QColor(255, 42, 68, 220), 1.4))
        p.drawLine(QPointF(start_x - 16, wave_y), QPointF(start_x + (bars - 1) * bar_spacing + 16, wave_y))

        if self._state == "Listening":
            energy = 0.35 + self._audio_level * 1.25
        elif self._state == "Speaking":
            energy = 0.65 + 0.75 * max(self._speech_energy, mouth_open)
        elif self._state in ("Thinking", "Executing"):
            energy = 0.62
        else:
            energy = 0.40

        for i in range(bars):
            dist_center = 1.0 - abs(i - (bars - 1) / 2.0) / ((bars - 1) / 2.0)
            env = 0.05 + 0.95 * (dist_center ** 1.9)
            mod = abs(math.sin(self._phase * 3.1 + i * 0.62 + 0.4))
            half_h = max(1.5, (2.5 + 21.0 * energy * mod) * env)
            bx = start_x + i * bar_spacing
            p.setPen(QPen(QColor("#FF1430"), 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(bx, wave_y - half_h), QPointF(bx, wave_y + half_h))
