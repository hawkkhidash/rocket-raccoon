"""ROCKET AI — Central Tactical Raccoon Holographic Stage, HUD Rings & Phoneme Lip-Sync."""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from core.config import get_bundle_root


class AssistantOrbWidget(QWidget):
    """Centerpiece Tactical Raccoon AI Hologram Stage with rotating HUD rings, platform, banner & Viseme lip-sync."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(400, 380)
        self._state = "Idle"
        self._phase = 0.0
        self._audio_level = 0.0
        self._primary = QColor("#00D9FF")
        self._secondary = QColor("#087BFF")
        self._accent_red = QColor("#FF304F")

        clean_path = get_bundle_root() / "ui" / "assets" / "rocket_bust_clean.png"
        avatar_path = clean_path if clean_path.exists() else (get_bundle_root() / "ui" / "assets" / "rocket_avatar.png")
        self._avatar_pixmap = QPixmap(str(avatar_path)) if avatar_path.exists() else QPixmap()

        self._stage_cache: QPixmap | None = None
        self._stage_cache_key: tuple[int, int, float, str, str, str] | None = None

        # Tightly feathered facial feature patches (preserving natural eyes, brows, cheeks, jaw)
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

        # Real-time phoneme Viseme targets (A/E/I/O/U, teeth, M/B/P lip press, neutral)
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

        # Natural blink & micro-expressions
        now_t = time.monotonic()
        self._next_blink_at = now_t + random.uniform(2.8, 5.4)
        self._blink_started_at = 0.0
        self._blink = 0.0
        self._brow_l_dy = 0.0
        self._brow_r_dy = 0.0
        self._gaze_dx = 0.0
        self._gaze_dy = 0.0

        # State animation energy
        self._light_energy = 0.30
        self._exec_burst = 0.0
        self._error_pulse = 0.0
        self._success_pulse = 0.0
        self._quality = "balanced"

        # Floating holographic perimeter particles
        self._particle_seeds = [
            (-0.78, -0.44, 1.9, 0.2, False),
            (0.80, -0.40, 2.0, 1.3, False),
            (-0.88, 0.08, 1.7, 2.1, True),
            (0.90, 0.06, 1.9, 3.0, False),
            (-0.64, 0.56, 1.8, 0.8, False),
            (0.62, 0.58, 1.8, 2.6, True),
            (-0.36, -0.82, 1.6, 1.7, False),
            (0.38, -0.82, 1.6, 4.1, False),
            (-0.20, 0.78, 1.7, 3.5, True),
            (0.24, 0.78, 1.7, 5.0, False),
            (-0.92, -0.22, 1.5, 1.1, False),
            (0.92, -0.20, 1.5, 2.4, False),
            (-0.52, -0.68, 1.7, 2.9, False),
            (0.54, -0.68, 1.7, 5.5, True),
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
            interval = 24 if self._state == "Speaking" else 33
        else:
            interval = 30 if self._state == "Speaking" else 42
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
        elif state == "Success":
            self._success_pulse = 1.0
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
        self.set_speech_viseme(openness, 0.0, 0.25 if openness > 0.2 else 0.0, 0.0, energy)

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

        # 1. Natural eye blink cycle (~3.2 - 6.0s)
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
            step = 0.20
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
            target_light = 0.68 + 0.32 * self._speech_energy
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
                step = 0.12 + self._audio_level * 0.08
                target_light = 0.60 + self._audio_level * 0.40
            elif self._state == "Thinking":
                step = 0.17
                target_light = 0.72
            elif self._state == "Executing":
                step = 0.19
                target_light = 0.88
            elif self._state == "Error":
                step = 0.11
                target_light = 0.76
            elif self._state == "Success":
                step = 0.14
                target_light = 0.85
            else:
                step = 0.052
                target_light = 0.36

        # 3. Expressive eyebrow & eye-focus transitions
        if self._state == "Thinking":
            tgt_bl, tgt_br = -2.2, 0.6
            tgt_gx, tgt_gy = -1.5, -1.0
        elif self._state == "Speaking":
            tgt_bl = -1.2 * max(self._speech_energy, 0.3)
            tgt_br = -0.7 * max(self._speech_energy, 0.3)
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
        if self._success_pulse > 0.0:
            self._success_pulse = max(0.0, self._success_pulse - 0.045)

        self._phase = (self._phase + step) % (200.0 * math.pi)
        self.update()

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

    @staticmethod
    def _mask_character_cutout(scaled: QPixmap, px_size: int, dpr: float) -> QPixmap:
        """Trim outer legacy rings cleanly from rocket_avatar.png leaving pure rimlit Raccoon bust."""
        cutout = scaled.copy()
        cutout.setDevicePixelRatio(dpr)
        mask = QPixmap(cutout.size())
        mask.setDevicePixelRatio(dpr)
        mask.fill(Qt.transparent)
        mp = QPainter(mask)
        mp.setRenderHint(QPainter.Antialiasing)
        mp.setPen(Qt.NoPen)

        cx = px_size * 0.50
        cy = px_size * 0.47
        rx = px_size * 0.285
        ry = px_size * 0.255
        mp.save()
        mp.translate(cx, cy)
        mp.scale(1.0, ry / max(1.0, rx))
        rg = QRadialGradient(QPointF(0.0, 0.0), rx)
        rg.setColorAt(0.0, QColor(0, 0, 0, 255))
        rg.setColorAt(0.76, QColor(0, 0, 0, 255))
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        mp.setBrush(rg)
        mp.drawEllipse(QPointF(0.0, 0.0), rx, rx)
        mp.restore()
        mp.end()

        cp = QPainter(cutout)
        cp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        cp.drawPixmap(0, 0, mask)
        cp.end()
        return cutout

    def _geometry_metrics(self, w: float, h: float) -> tuple[float, float, float, float]:
        cx = w * 0.50
        halo_r = min(h * 0.44, w * 0.44, 240.0)
        cy = min(h * 0.38, h - 165.0)
        podium_y = max(cy + halo_r * 0.66, h - 58.0)
        return cx, cy, halo_r, podium_y

    def _rebuild_stage_cache(self, width: int, height: int, dpr: float) -> None:
        """Render stationary futuristic cyan/blue HUD rings, tactical suit projection, platform & RACCOON AI banner."""
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        w, h = float(width), float(height)
        cx, cy, halo_r, podium_y = self._geometry_metrics(w, h)

        # 1. Deep cyan & neon-blue circular volumetric aura behind HUD
        aura = QRadialGradient(QPointF(cx, cy), halo_r * 1.25)
        aura.setColorAt(0.0, QColor(0, 217, 255, 86))
        aura.setColorAt(0.45, QColor(8, 123, 255, 42))
        aura.setColorAt(0.85, QColor(2, 12, 28, 18))
        aura.setColorAt(1.0, QColor(2, 8, 18, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(aura)
        p.drawEllipse(QPointF(cx, cy), halo_r * 1.25, halo_r * 1.25)

        # 2. Concentric Holographic Circular HUD behind Rocket (reference blueprint)
        p.save()
        p.setBrush(Qt.NoBrush)
        # Outer thin halo ring
        p.setPen(QPen(QColor(0, 217, 255, 95), 1.4))
        p.drawEllipse(QPointF(cx, cy), halo_r * 1.00, halo_r * 1.00)
        # Thick cyan structural ring segments
        p.setPen(QPen(QColor(0, 217, 255, 200), 6.0, Qt.SolidLine, Qt.FlatCap))
        r_thick = halo_r * 0.88
        rect_t = QRectF(cx - r_thick, cy - r_thick, r_thick * 2, r_thick * 2)
        for sd, sp in [(42, 62), (124, 58), (208, 42), (-38, 62)]:
            p.drawArc(rect_t, sd * 16, sp * 16)
        # Inner neon-blue dashed telemetry ring
        p.setPen(QPen(QColor(8, 123, 255, 165), 2.0, Qt.DashLine))
        p.drawEllipse(QPointF(cx, cy), halo_r * 0.77, halo_r * 0.77)

        # Fine degree tick marks around circle perimeter
        r_tick_in = halo_r * 0.92
        r_tick_out = halo_r * 0.97
        for deg in range(0, 360, 10):
            rad = math.radians(deg)
            is_cardinal = deg % 45 == 0
            p.setPen(QPen(QColor(0, 217, 255, 190 if is_cardinal else 90), 1.8 if is_cardinal else 1.0))
            p.drawLine(
                QPointF(cx + math.cos(rad) * r_tick_in, cy + math.sin(rad) * r_tick_in),
                QPointF(cx + math.cos(rad) * r_tick_out, cy + math.sin(rad) * r_tick_out),
            )

        # Reference flanking tactical micro-nodes & callout lines around central HUD circle
        if self._quality != "low" and w >= 420:
            # Top-right circular target mini-radar badge
            mr_cx = cx + halo_r * 1.06
            mr_cy = cy - halo_r * 0.62
            p.setPen(QPen(QColor(0, 217, 255, 175), 1.4))
            p.setBrush(QColor(3, 14, 30, 180))
            p.drawEllipse(QPointF(mr_cx, mr_cy), 22.0, 22.0)
            p.drawEllipse(QPointF(mr_cx, mr_cy), 13.0, 13.0)
            p.drawEllipse(QPointF(mr_cx, mr_cy), 5.0, 5.0)
            p.drawLine(QPointF(cx + halo_r * 0.85, cy - halo_r * 0.45), QPointF(mr_cx - 18.0, mr_cy + 10.0))

            # Left compact callout brackets with subtle tactical labels
            lx = cx - halo_r * 1.08
            f_hud = QFont("Consolas", 7, QFont.Bold)
            p.setFont(f_hud)
            for bx, by, bw, bh, tag, ty_join in [
                (lx - 72.0, cy - halo_r * 0.68, 78.0, 26.0, "TAC-HUD // 01", cy - halo_r * 0.40),
                (lx - 60.0, cy - halo_r * 0.08, 66.0, 22.0, "VIS-SYNC", cy),
            ]:
                p.setPen(QPen(QColor(0, 217, 255, 145), 1.2))
                p.setBrush(QColor(3, 14, 30, 165))
                p.drawRect(QRectF(bx, by, bw, bh))
                p.setPen(QColor("#8AE8FF"))
                p.drawText(QRectF(bx + 4.0, by, bw - 8.0, bh), Qt.AlignVCenter | Qt.AlignLeft, tag)
                p.setPen(QPen(QColor(0, 217, 255, 135), 1.1))
                p.drawLine(QPointF(bx + bw, by + bh * 0.5), QPointF(cx - halo_r * 0.85, ty_join))
        p.restore()

        # 3. Sculpted Volumetric Hologram Beam & Striped Tail Silhouette rising from Platform to Bust
        beam_top = cy + halo_r * 0.34
        banner_top_est = podium_y - 76.0
        if banner_top_est > beam_top:
            p.save()
            top_hw = halo_r * 0.44
            bot_hw = halo_r * 0.25
            cone = QPolygonF([
                QPointF(cx - top_hw, beam_top),
                QPointF(cx + top_hw, beam_top),
                QPointF(cx + bot_hw, podium_y - 10.0),
                QPointF(cx - bot_hw, podium_y - 10.0),
            ])
            cg = QLinearGradient(cx, beam_top, cx, podium_y)
            cg.setColorAt(0.0, QColor(0, 217, 255, 0))
            cg.setColorAt(0.35, QColor(8, 123, 255, 36))
            cg.setColorAt(0.75, QColor(0, 217, 255, 88))
            cg.setColorAt(1.0, QColor(220, 252, 255, 140))
            p.setPen(Qt.NoPen)
            p.setBrush(cg)
            p.drawPolygon(cone)
            for frac in (-0.75, -0.45, -0.15, 0.15, 0.45, 0.75):
                p.setPen(QPen(QColor(0, 217, 255, 72) if frac >= 0 else QColor(255, 48, 79, 52), 1.0))
                p.drawLine(QPointF(cx + frac * top_hw, beam_top + 8.0), QPointF(cx + frac * bot_hw, podium_y - 12.0))
            p.restore()

        # 4. Crisp Rocket Raccoon Portrait & Goggles (cleanly feathered silhouette centered cleanly above platform)
        if not self._avatar_pixmap.isNull():
            img_r = halo_r * 1.10
            px_size = max(16, int(round(img_r * 2.0 * dpr)))
            scaled = self._avatar_pixmap.scaled(px_size, px_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)

            # Extract facial patches normalized around cy_face (shifted subtly to align chest cleanly with hologram beam)
            cy_face = cy + halo_r * 0.04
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

            target_rect = QRectF(cx - img_r, cy_face - img_r, img_r * 2.0, img_r * 2.0)
            p.drawPixmap(target_rect, scaled, QRectF(scaled.rect()))

        # 5. Glowing Circular Futuristic Holographic Platform / Podium Beneath Rocket
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        plat_rx = min(w * 0.36, halo_r * 1.18)
        plat_ry = min(38.0, halo_r * 0.17)
        for scale, lw, col in [
            (1.00, 2.2, QColor(0, 217, 255, 195)),
            (0.84, 3.0, QColor(8, 123, 255, 220)),
            (0.68, 2.0, QColor(0, 240, 255, 235)),
            (0.46, 1.8, QColor(255, 48, 79, 175)),
        ]:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(col, lw))
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * scale, plat_ry * scale)

        # Bright hologram platform emitter core
        core_g = QRadialGradient(QPointF(cx, podium_y), plat_rx * 0.65)
        core_g.setColorAt(0.0, QColor(235, 254, 255, 210))
        core_g.setColorAt(0.32, QColor(0, 217, 255, 165))
        core_g.setColorAt(0.75, QColor(8, 123, 255, 55))
        core_g.setColorAt(1.0, QColor(0, 217, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(core_g)
        p.drawEllipse(QPointF(cx, podium_y), plat_rx * 0.85, plat_ry * 0.95)
        p.restore()

        # 6. Bold Chamfered Holographic Banner: RACCOON AI / YOUR AI ASSISTANT
        banner_w = min(340.0, w * 0.72)
        banner_h = 62.0
        banner_top = podium_y - banner_h - 14.0
        cham = 16.0
        banner_poly = QPolygonF([
            QPointF(cx - banner_w * 0.5 + cham, banner_top),
            QPointF(cx + banner_w * 0.5 - cham, banner_top),
            QPointF(cx + banner_w * 0.5, banner_top + banner_h * 0.5),
            QPointF(cx + banner_w * 0.5 - cham, banner_top + banner_h),
            QPointF(cx - banner_w * 0.5 + cham, banner_top + banner_h),
            QPointF(cx - banner_w * 0.5, banner_top + banner_h * 0.5),
        ])
        b_bg = QLinearGradient(cx, banner_top, cx, banner_top + banner_h)
        b_bg.setColorAt(0.0, QColor(5, 22, 48, 225))
        b_bg.setColorAt(0.5, QColor(3, 14, 34, 232))
        b_bg.setColorAt(1.0, QColor(4, 20, 44, 225))
        p.setBrush(b_bg)
        p.setPen(QPen(QColor(0, 217, 255, 90), 5.0))
        p.drawPolygon(banner_poly)
        p.setPen(QPen(QColor("#00D9FF"), 1.8))
        p.drawPolygon(banner_poly)

        # Red accent corner ticks on RACCOON AI bezel
        p.setPen(QPen(QColor("#FF304F"), 2.0))
        p.drawLine(
            QPointF(cx - banner_w * 0.36, banner_top + 2.0),
            QPointF(cx - banner_w * 0.18, banner_top + 2.0),
        )
        p.drawLine(
            QPointF(cx + banner_w * 0.18, banner_top + banner_h - 2.0),
            QPointF(cx + banner_w * 0.36, banner_top + banner_h - 2.0),
        )

        # Title: RACCOON AI
        p.setPen(QColor("#F4FAFF"))
        f_title = QFont("Segoe UI", 21, QFont.Black)
        f_title.setLetterSpacing(QFont.AbsoluteSpacing, 2.2)
        p.setFont(f_title)
        p.drawText(QRectF(cx - banner_w * 0.46, banner_top + 5.0, banner_w * 0.92, 32.0), Qt.AlignCenter, "RACCOON AI")

        # Subtitle flanking lines + YOUR AI ASSISTANT
        sub_y = banner_top + 45.0
        p.setPen(QPen(QColor(0, 217, 255, 165), 1.2))
        p.drawLine(QPointF(cx - banner_w * 0.38, sub_y), QPointF(cx - banner_w * 0.23, sub_y))
        p.drawLine(QPointF(cx + banner_w * 0.23, sub_y), QPointF(cx + banner_w * 0.38, sub_y))

        p.setPen(QColor("#98EEFF"))
        f_sub = QFont("Segoe UI", 9, QFont.Bold)
        f_sub.setLetterSpacing(QFont.AbsoluteSpacing, 2.4)
        p.setFont(f_sub)
        p.drawText(QRectF(cx - banner_w * 0.44, banner_top + 36.0, banner_w * 0.88, 18.0), Qt.AlignCenter, "YOUR AI ASSISTANT")

        p.end()
        self._stage_cache = pix
        self._stage_cache_key = (
            width,
            height,
            dpr,
            self._quality,
            self._primary.name(),
            self._secondary.name(),
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = float(self.width()), float(self.height())
        cx, cy, halo_r, podium_y = self._geometry_metrics(w, h)
        dpr = float(self.devicePixelRatioF())

        cache_key = (self.width(), self.height(), dpr, self._quality, self._primary.name(), self._secondary.name())
        if self._stage_cache is None or self._stage_cache_key != cache_key:
            self._rebuild_stage_cache(self.width(), self.height(), dpr)

        if self._stage_cache is not None:
            p.drawPixmap(0, 0, self._stage_cache)

        self._paint_state_lighting(p, cx, cy, halo_r, podium_y, w)
        self._paint_face_expressions(p, cx, cy + halo_r * 0.04, halo_r * 1.10)

    def _paint_state_lighting(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        halo_r: float,
        podium_y: float,
        w: float,
    ) -> None:
        """Render state-reactive rotating holographic arcs, energy waves & subtle particles."""
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.8)
        le = self._light_energy

        p.setBrush(Qt.NoBrush)
        deg_cw = int((self._phase * (42.0 if self._state in ("Thinking", "Executing") else 22.0)) % 360.0)
        deg_ccw = int((-self._phase * (48.0 if self._state in ("Thinking", "Executing") else 26.0)) % 360.0)

        if self._state == "Error":
            cyan_a, red_a = 65, int(170 + 80 * pulse)
        elif self._state == "Listening":
            cyan_a, red_a = int(150 + 95 * max(pulse, self._audio_level)), 48
        elif self._state == "Speaking":
            cyan_a = int(145 + 100 * max(self._speech_energy, self._mouth_open))
            red_a = int(80 + 95 * self._speech_energy)
        elif self._state in ("Thinking", "Executing", "Success"):
            cyan_a, red_a = int(160 + 90 * pulse), int(75 + 65 * (1.0 - pulse))
        else:
            cyan_a, red_a = int(105 + 45 * pulse), 42

        for r_mult, start_d, span_d, col, pw in [
            (0.91, deg_cw, 58, QColor(0, 217, 255, cyan_a), 2.8),
            (0.91, (deg_cw + 180) % 360, 58, QColor(8, 123, 255, cyan_a), 2.6),
            (0.98, deg_ccw, 40, QColor(0, 240, 255, int(cyan_a * 0.78)), 1.8),
            (0.98, (deg_ccw + 180) % 360, 34, QColor(255, 48, 79, red_a), 2.0),
        ]:
            rr = halo_r * r_mult
            p.setPen(QPen(col, pw, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(cx - rr, cy - rr, rr * 2, rr * 2), start_d * 16, span_d * 16)

        # Listening expanding cyan energy ripple / Executing flash / Error warning ring / Success confirmation wave
        if self._state == "Listening":
            prog = (self._phase * 0.25) % 1.0
            wr = halo_r * (0.86 + 0.16 * prog)
            wa = int((1.0 - prog) * (105 + 115 * max(0.35, self._audio_level)))
            p.setPen(QPen(QColor(0, 217, 255, wa), 2.4))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._exec_burst > 0.02:
            wr = halo_r * (0.86 + 0.20 * (1.0 - self._exec_burst))
            wa = int(self._exec_burst * 220)
            p.setPen(QPen(QColor(0, 240, 255, wa), 3.2))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._success_pulse > 0.02:
            wr = halo_r * (0.88 + 0.16 * (1.0 - self._success_pulse))
            wa = int(self._success_pulse * 210)
            p.setPen(QPen(QColor(0, 245, 196, wa), 2.8))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._state == "Error" or self._error_pulse > 0.05:
            ea = int(max(0.45 if self._state == "Error" else 0.0, self._error_pulse) * 195)
            p.setPen(QPen(QColor(255, 48, 79, ea), 3.0))
            p.drawEllipse(QPointF(cx, cy), halo_r * 0.94, halo_r * 0.94)

        # Podium audio-reactive neon ring during Speaking / Listening
        if self._state in ("Speaking", "Listening") and self._quality != "low":
            plat_rx = min(w * 0.36, halo_r * 1.18)
            plat_ry = min(38.0, halo_r * 0.17)
            react = max(self._audio_level, self._speech_energy, self._mouth_open)
            p.setPen(QPen(QColor(0, 235, 255, int(75 + 140 * react)), 2.2))
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * (0.92 + 0.08 * react), plat_ry * (0.92 + 0.08 * react))

        # Floating holographic particles
        p.setPen(Qt.NoPen)
        p_limit = 4 if self._quality == "low" else (9 if self._quality == "balanced" else len(self._particle_seeds))
        for sx_f, sy_f, sr, seed, is_red in self._particle_seeds[:p_limit]:
            rise = ((self._phase * 0.045 + seed * 0.17) % 0.16) - 0.08
            sway = math.sin(self._phase * 0.65 + seed) * 4.0
            px = cx + sx_f * halo_r + sway
            py = cy + (sy_f - rise) * halo_r
            twinkle = 0.55 + 0.45 * math.sin(self._phase * 1.4 + seed)
            base_c = QColor(255, 48, 79, int(170 * twinkle * le + 35)) if is_red else QColor(0, 217, 255, int(195 * twinkle * le + 55))
            p.setBrush(base_c)
            p.drawEllipse(QPointF(px, py), sr * 1.8, sr * 1.8)
            p.setBrush(QColor(255, 255, 255, int(175 * twinkle)))
            p.drawEllipse(QPointF(px, py), sr * 0.72, sr * 0.72)

        p.restore()

    def _paint_face_expressions(self, p: QPainter, cx: float, cy: float, halo_r: float) -> None:
        """Render realistic eye blinks, gaze focus glints, brow motion, cheeks & phoneme mouth shapes."""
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

        eye_centers = [
            (cx + (0.433 - 0.5) * 2.0 * halo_r, cy + (0.536 - 0.5) * 2.0 * halo_r),
            (cx + (0.577 - 0.5) * 2.0 * halo_r, cy + (0.534 - 0.5) * 2.0 * halo_r),
        ]
        eye_rx = halo_r * 0.036
        eye_ry = halo_r * 0.024

        if self._blink > 0.04:
            p.setPen(Qt.NoPen)
            lid_col = QColor(10, 14, 24, int(235 * min(1.0, self._blink * 1.15)))
            for ex, ey in eye_centers:
                lid_h = eye_ry * 1.9 * self._blink
                p.setBrush(lid_col)
                p.drawEllipse(QPointF(ex, ey - eye_ry * 0.2), eye_rx * 1.15, max(1.5, lid_h))
                p.setPen(QPen(QColor(35, 48, 68, int(190 * self._blink)), 1.2))
                p.drawArc(
                    QRectF(ex - eye_rx, ey - eye_ry * 0.4, eye_rx * 2.0, max(2.0, lid_h * 1.2)),
                    180 * 16,
                    180 * 16,
                )
                p.setPen(Qt.NoPen)
        else:
            glint_alpha = 150 if self._state in ("Listening", "Speaking", "Thinking") else 78
            p.setPen(Qt.NoPen)
            for ex, ey in eye_centers:
                gx = ex + self._gaze_dx
                gy = ey + self._gaze_dy
                p.setBrush(QColor(255, 48, 79, int(glint_alpha * 0.60)))
                p.drawEllipse(QPointF(gx, gy), halo_r * 0.011, halo_r * 0.011)
                p.setBrush(QColor(255, 235, 240, glint_alpha))
                p.drawEllipse(QPointF(gx - halo_r * 0.004, gy - halo_r * 0.004), halo_r * 0.0045, halo_r * 0.0045)

        if self._quality != "low":
            p.save()
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            goggle_a = int(38 + 44 * self._light_energy)
            for gx_n, gy_n, col in [
                (0.422, 0.392, QColor(0, 217, 255, goggle_a)),
                (0.576, 0.390, QColor(0, 217, 255, goggle_a)),
            ]:
                gx = cx + (gx_n - 0.5) * 2.0 * halo_r
                gy = cy + (gy_n - 0.5) * 2.0 * halo_r
                p.setPen(QPen(col, 1.5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(gx - halo_r * 0.030, gy + halo_r * 0.012), QPointF(gx + halo_r * 0.018, gy - halo_r * 0.016))
            p.restore()

        mx = cx - 0.008 * halo_r
        my = cy + 0.256 * halo_r
        open_y = self._mouth_open
        spread = self._spread_x
        teeth = self._teeth
        pressed = self._pressed

        if pressed > 0.20 and open_y < 0.14:
            p.setPen(QPen(QColor(8, 3, 6, int(195 * pressed)), 2.4, Qt.SolidLine, Qt.RoundCap))
            hw = halo_r * (0.042 * (1.0 + 0.12 * spread))
            p.drawLine(QPointF(mx - hw, my + 1.0), QPointF(mx + hw, my + 1.0))
        elif open_y > 0.02:
            jaw_drop = open_y * halo_r * 0.046
            cav_rx = halo_r * max(0.024, 0.042 * (1.0 + 0.34 * spread))
            cav_ry = max(1.8, jaw_drop * 0.72)

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(16, 4, 8, 248))
            p.drawEllipse(QPointF(mx, my + jaw_drop * 0.34), cav_rx, cav_ry)

            if teeth > 0.24 and open_y > 0.12:
                tooth_w = cav_rx * 1.25
                tooth_h = max(1.5, min(cav_ry * 0.55, halo_r * 0.012 * teeth))
                p.setBrush(QColor(235, 245, 255, int(205 * min(1.0, teeth))))
                p.drawRoundedRect(
                    QRectF(mx - tooth_w * 0.5, my + jaw_drop * 0.06, tooth_w, tooth_h),
                    2.0,
                    2.0,
                )

            if open_y > 0.32:
                p.setBrush(QColor(168, 44, 66, int(115 * open_y)))
                p.drawEllipse(QPointF(mx, my + jaw_drop * 0.58), cav_rx * 0.55, cav_ry * 0.38)

            if self._jaw_pix is not None:
                jr = QRectF(
                    cx + self._jaw_norm_rect.x() * halo_r,
                    cy + self._jaw_norm_rect.y() * halo_r + jaw_drop,
                    self._jaw_norm_rect.width() * halo_r,
                    self._jaw_norm_rect.height() * halo_r,
                )
                p.drawPixmap(jr, self._jaw_pix, QRectF(self._jaw_pix.rect()))


RocketHologramStage = AssistantOrbWidget
