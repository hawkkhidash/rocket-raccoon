"""High-contrast static Rocket hologram with full cyber-circuit rings, projection grid cone, and waveform."""

from __future__ import annotations

import math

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
    """Dead-center high-contrast Rocket hologram with moving center FX, talking motion, and waveform."""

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
        self._scaled_avatar: QPixmap | None = None
        self._scaled_avatar_key: tuple[int, float] | None = None

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(75)  # Lightweight idle hover FPS (~13fps); boosts cleanly when active

    def set_theme_colors(self, primary_hex: str, secondary_hex: str) -> None:
        self._primary = QColor(primary_hex)
        self._secondary = QColor(secondary_hex)
        self.update()

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            interval = 75 if state == "Idle" else 42
            self._timer.start(interval)
            self.update()

    def set_audio_level(self, level: float) -> None:
        self._audio_level = max(0.0, min(1.0, float(level)))
        if self._state == "Listening":
            self.update()

    def _tick(self) -> None:
        if self._state == "Speaking":
            step = 0.28
        elif self._state in ("Thinking", "Executing"):
            step = 0.19
        elif self._state == "Listening":
            step = 0.16 + self._audio_level * 0.10
        else:
            step = 0.11
        self._phase = (self._phase + step) % (200.0 * math.pi)
        self.update()

    def _window_center_x(self, fallback_w: float) -> float:
        win = self.window()
        if win is not None and win.width() > 0:
            local_pt = self.mapFrom(win, QPoint(int(round(win.width() * 0.50)), 0))
            return float(local_pt.x())
        return fallback_w * 0.50

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        w, h = float(self.width()), float(self.height())
        cx = self._window_center_x(w)
        cy = h * 0.45
        halo_r = min(h * 0.46, w * 0.45, 250.0)

        # 1. Deep contrast crimson (left) & cobalt-blue (right) ambient hologram glow
        max_bloom_r = min(cx - 4.0, w - cx - 4.0, halo_r * 1.15)
        if max_bloom_r > 40.0:
            bloom_l = QRadialGradient(QPointF(cx - halo_r * 0.25, cy), max_bloom_r)
            bloom_l.setColorAt(0.0, QColor(255, 14, 38, 120))
            bloom_l.setColorAt(0.55, QColor(220, 8, 30, 40))
            bloom_l.setColorAt(1.0, QColor(220, 8, 30, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(bloom_l)
            p.drawEllipse(QPointF(cx - halo_r * 0.25, cy), max_bloom_r, max_bloom_r)

            bloom_r = QRadialGradient(QPointF(cx + halo_r * 0.25, cy), max_bloom_r)
            bloom_r.setColorAt(0.0, QColor(0, 145, 255, 115))
            bloom_r.setColorAt(0.55, QColor(0, 100, 255, 38))
            bloom_r.setColorAt(1.0, QColor(0, 100, 255, 0))
            p.setBrush(bloom_r)
            p.drawEllipse(QPointF(cx + halo_r * 0.25, cy), max_bloom_r, max_bloom_r)

        # 2. Holographic Projection Grid Cone feeding cleanly into raised AI Podium core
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

        # Vertical holographic grid rays inside projection cone
        for i in range(-6, 7):
            frac = i / 6.0
            tx = cx + frac * beam_top_half_w * 0.92
            bx = cx + frac * beam_bot_half_w * 0.92
            ray_col = QColor(255, 45, 75, 85) if frac < 0 else QColor(0, 210, 255, 95)
            p.setPen(QPen(ray_col, 1.0))
            p.drawLine(QPointF(tx, beam_top_y + 12), QPointF(bx, podium_y))

        # Horizontal scanline arcs + animated hologram projector beam sweep across cone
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

        sweep_f = 1.0 - ((self._phase * 0.22) % 1.0)
        sweep_y = beam_top_y + (podium_y - beam_top_y) * sweep_f
        sweep_hw = beam_top_half_w + (beam_bot_half_w - beam_top_half_w) * sweep_f
        sweep_g = QLinearGradient(cx - sweep_hw, sweep_y, cx + sweep_hw, sweep_y)
        sweep_g.setColorAt(0.0, QColor(0, 229, 255, 0))
        sweep_g.setColorAt(0.50, QColor(200, 248, 255, 155))
        sweep_g.setColorAt(1.0, QColor(255, 42, 75, 0))
        p.setPen(QPen(sweep_g, 2.2))
        p.drawLine(QPointF(cx - sweep_hw, sweep_y), QPointF(cx + sweep_hw, sweep_y))

        # 3. Expressive motion transform for Rocket hologram (lively talk animation when speaking!)
        syllable = 0.0
        if self._state == "Speaking":
            syllable = 0.45 + 0.55 * abs(math.sin(self._phase * 2.35)) * (
                0.65 + 0.35 * math.cos(self._phase * 3.85)
            )
            bob_y = -math.sin(self._phase * 2.1) * 5.2 - syllable * 3.2
            tilt_deg = math.sin(self._phase * 1.15) * 2.5
            scale_f = 1.0 + 0.030 * syllable
        elif self._state == "Listening":
            bob_y = math.sin(self._phase * 0.9) * (2.5 + self._audio_level * 4.5)
            tilt_deg = math.sin(self._phase * 0.7) * (0.8 + self._audio_level * 1.4)
            scale_f = 1.0 + self._audio_level * 0.032
        elif self._state in ("Thinking", "Executing"):
            bob_y = math.sin(self._phase * 1.2) * 3.2
            tilt_deg = math.sin(self._phase * 0.85) * 1.2
            scale_f = 1.012
        else:
            bob_y = math.sin(self._phase * 0.75) * 1.8
            tilt_deg = 0.0
            scale_f = 1.0

        # Active voice aura pulse directly behind Rocket while talking/listening
        if self._state == "Speaking" or (self._state == "Listening" and self._audio_level > 0.08):
            aura_strength = syllable if self._state == "Speaking" else self._audio_level
            aura_r = halo_r * (0.64 + 0.10 * aura_strength)
            aura_col = QColor(255, 34, 68, int(55 + 95 * aura_strength)) if self._state == "Speaking" else QColor(0, 215, 255, int(45 + 85 * aura_strength))
            aura_g = QRadialGradient(QPointF(cx, cy + bob_y), aura_r)
            aura_g.setColorAt(0.0, aura_col)
            aura_g.setColorAt(0.65, QColor(0, 175, 255, int(25 + 45 * aura_strength)))
            aura_g.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(aura_g)
            p.drawEllipse(QPointF(cx, cy + bob_y), aura_r, aura_r)

        if not self._avatar_pixmap.isNull():
            dpr = float(self.devicePixelRatioF())
            px_size = max(16, int(round(halo_r * 2.0 * dpr)))
            av_key = (px_size, dpr)
            if self._scaled_avatar is None or self._scaled_avatar_key != av_key:
                scaled = self._avatar_pixmap.scaled(px_size, px_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                scaled.setDevicePixelRatio(dpr)
                self._scaled_avatar = scaled
                self._scaled_avatar_key = av_key
            p.save()
            p.translate(cx, cy + bob_y)
            if abs(tilt_deg) > 0.01:
                p.rotate(tilt_deg)
            if abs(scale_f - 1.0) > 0.001:
                p.scale(scale_f, scale_f)
            target_rect = QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0)
            p.drawPixmap(target_rect, self._scaled_avatar, QRectF(self._scaled_avatar.rect()))
            p.restore()

        # Long-exposure additive light accumulation + animated sweeping circuit arcs & orbital photon nodes
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)

        # Base rim streaks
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

        # Animated counter-rotating holographic energy arcs sweeping around Rocket
        deg_cw = int((self._phase * 28.0) % 360.0)
        deg_ccw = int((-self._phase * 36.0) % 360.0)
        energy_alpha = 185 if self._state == "Speaking" else 135
        moving_arcs = [
            (0.90, deg_cw, 46, QColor(0, 230, 255, energy_alpha), 3.2),
            (0.90, (deg_cw + 180) % 360, 42, QColor(255, 28, 60, energy_alpha), 3.2),
            (0.98, deg_ccw, 34, QColor(255, 70, 96, int(energy_alpha * 0.85)), 2.2),
            (0.98, (deg_ccw + 180) % 360, 34, QColor(80, 220, 255, int(energy_alpha * 0.85)), 2.2),
        ]
        for r_mult, st_deg, sp_deg, arc_c, pw in moving_arcs:
            rr = halo_r * r_mult
            r_rect = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
            p.setPen(QPen(arc_c, pw, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r_rect, st_deg * 16, sp_deg * 16)

        # Orbiting elliptical photon nodes circling Rocket along the cyan ring plane
        p.setPen(Qt.NoPen)
        for node_i in range(4):
            ang = self._phase * 0.85 + node_i * (math.pi * 0.5)
            ox = cx + math.cos(ang) * halo_r * 0.94
            oy = cy + math.sin(ang) * halo_r * 0.22
            n_col = QColor(0, 230, 255, 195) if node_i % 2 == 0 else QColor(255, 36, 70, 195)
            ng = QRadialGradient(QPointF(ox, oy), 15.0)
            ng.setColorAt(0.0, QColor(255, 255, 255, 235))
            ng.setColorAt(0.35, n_col)
            n0 = QColor(n_col)
            n0.setAlpha(0)
            ng.setColorAt(1.0, n0)
            p.setBrush(ng)
            p.drawEllipse(QPointF(ox, oy), 15.0, 11.0)

        # Rim long-exposure flare hotspots (top-left red flare, top-right blue flare, orbital ring tips)
        rim_flares = [
            (-0.62, -0.58, QColor(255, 28, 56, 170), 46.0),
            (0.62, -0.56, QColor(0, 185, 255, 165), 46.0),
            (-0.88, 0.14, QColor(0, 225, 255, 185), 34.0),
            (0.88, 0.06, QColor(0, 225, 255, 185), 34.0),
        ]
        for fx_f, fy_f, fcol, fr in rim_flares:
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

        # Glowing sparks rising smoothly upward from the AI emitter cone around Rocket
        sparks = [
            (-0.62, 0.25, "#FF2A42", 2.3, 0.0),
            (-0.48, 0.56, "#FF7084", 1.9, 1.1),
            (-0.32, 0.72, "#FFFFFF", 1.6, 2.3),
            (0.58, 0.22, "#00EAFF", 2.3, 0.7),
            (0.45, 0.58, "#60D4FF", 1.9, 1.9),
            (0.28, 0.74, "#FFFFFF", 1.6, 3.1),
            (-0.18, 0.82, "#FF3850", 1.9, 1.5),
            (0.20, 0.84, "#00EAFF", 1.9, 2.7),
        ]
        p.setPen(Qt.NoPen)
        for sx_f, sy_f, scol, sr, seed in sparks:
            rise = ((self._phase * 0.08 + seed * 0.19) % 0.42) - 0.18
            sway = math.sin(self._phase * 0.9 + seed) * 5.0
            sx = cx + sx_f * halo_r + sway
            sy = cy + (sy_f - rise) * halo_r
            p.setBrush(QColor(scol))
            p.drawEllipse(QPointF(sx, sy), sr, sr)

        # 4. Skewed "/ ROCKET ///" holographic nameplate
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

        # 5. High-contrast crimson waveform equalizer
        wave_y = plate_y + plate_h + 21
        bars = 68
        bar_spacing = min(4.3, (w * 0.68) / bars)
        start_x = cx - ((bars - 1) * bar_spacing) / 2.0

        p.setPen(QPen(QColor(255, 42, 68, 220), 1.4))
        p.drawLine(QPointF(start_x - 18, wave_y), QPointF(start_x + (bars - 1) * bar_spacing + 18, wave_y))

        if self._state == "Listening":
            energy = 0.35 + self._audio_level * 1.25
        elif self._state == "Speaking":
            energy = 0.72 + 0.68 * syllable
        elif self._state in ("Thinking", "Executing"):
            energy = 0.65
        else:
            energy = 0.44

        for i in range(bars):
            dist_center = 1.0 - abs(i - (bars - 1) / 2.0) / ((bars - 1) / 2.0)
            env = 0.05 + 0.95 * (dist_center ** 1.9)
            mod = abs(math.sin(self._phase * 3.1 + i * 0.58 + 0.4))
            half_h = max(1.5, (3.0 + 22.0 * energy * mod) * env)
            bx = start_x + i * bar_spacing
            p.setPen(QPen(QColor("#FF1430"), 2.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(bx, wave_y - half_h), QPointF(bx, wave_y + half_h))
            p.setPen(QPen(QColor(255, 225, 232, 240), 1.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(bx, wave_y - half_h * 0.45), QPointF(bx, wave_y + half_h * 0.45))
