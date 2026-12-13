"""ROCKET AI — Full-Body Tactical Raccoon Stage, Blooming Circular HUD Rings, 3D Podium & Viseme Lip-Sync."""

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
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from core.config import get_bundle_root


class AssistantOrbWidget(QWidget):
    """Centerpiece Full-Body Rocket Hologram Stage matching the Raccoon AI reference blueprint."""

    # Exact landmark coordinates measured on 588x850 rocket_fullbody.png (aspect 294:425)
    _FB_EYE_L = (0.384, 0.236)
    _FB_EYE_R = (0.562, 0.232)
    _FB_MOUTH = (0.470, 0.296)
    _FB_GOGGLE_L = (0.365, 0.132)
    _FB_GOGGLE_R = (0.565, 0.128)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(400, 380)
        self._state = "Idle"
        self._phase = 0.0
        self._audio_level = 0.0
        self._primary = QColor("#00D9FF")
        self._secondary = QColor("#087BFF")
        self._accent_red = QColor("#FF304F")

        assets_dir = get_bundle_root() / "ui" / "assets"
        fb_hd_path = assets_dir / "rocket_fullbody_hd.png"
        fb_path = fb_hd_path if fb_hd_path.exists() else (assets_dir / "rocket_fullbody.png")
        bust_path = assets_dir / "rocket_bust_clean.png"
        av_path = assets_dir / "rocket_avatar.png"

        self._use_fullbody = fb_path.exists()
        chosen = fb_path if fb_path.exists() else (bust_path if bust_path.exists() else av_path)
        self._avatar_pixmap = QPixmap(str(chosen)) if chosen.exists() else QPixmap()

        self._stage_cache: QPixmap | None = None
        self._stage_cache_key: tuple[int, int, float, str, str, str] | None = None

        # Feathered face expression patches
        self._jaw_pix: QPixmap | None = None
        self._jaw_uv: QRectF = QRectF()
        self._cheek_l_pix: QPixmap | None = None
        self._cheek_l_uv: QRectF = QRectF()
        self._cheek_r_pix: QPixmap | None = None
        self._cheek_r_uv: QRectF = QRectF()
        self._brow_l_pix: QPixmap | None = None
        self._brow_l_uv: QRectF = QRectF()
        self._brow_r_pix: QPixmap | None = None
        self._brow_r_uv: QRectF = QRectF()
        self._sprite_rect: QRectF = QRectF()

        # Phoneme Viseme animation state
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
        self._next_blink_at = now_t + random.uniform(2.8, 5.4)
        self._blink_started_at = 0.0
        self._blink = 0.0
        self._brow_l_dy = 0.0
        self._brow_r_dy = 0.0
        self._gaze_dx = 0.0
        self._gaze_dy = 0.0

        self._light_energy = 0.36
        self._exec_burst = 0.0
        self._error_pulse = 0.0
        self._success_pulse = 0.0
        self._quality = "balanced"

        # Floating glowing ember/hologram particle seeds around Rocket & podium
        self._particle_seeds = [
            (-0.82, -0.48, 2.1, 0.2, False),
            (0.84, -0.44, 2.2, 1.3, False),
            (-0.92, 0.08, 1.9, 2.1, True),
            (0.94, 0.06, 2.0, 3.0, False),
            (-0.68, 0.62, 2.0, 0.8, False),
            (0.66, 0.64, 2.0, 2.6, True),
            (-0.42, 0.88, 2.2, 1.4, False),
            (0.45, 0.88, 2.2, 3.9, False),
            (-0.34, -0.84, 1.8, 1.7, False),
            (0.36, -0.84, 1.8, 4.1, False),
            (-0.22, 0.78, 1.9, 3.5, True),
            (0.24, 0.78, 1.9, 5.0, False),
            (-0.94, -0.22, 1.6, 1.1, False),
            (0.94, -0.20, 1.6, 2.4, False),
            (-0.56, -0.70, 1.8, 2.9, False),
            (0.58, -0.70, 1.8, 5.5, True),
            (-0.74, 0.36, 1.7, 0.5, True),
            (0.76, 0.38, 1.8, 4.7, False),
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
            step = 0.20
            if (now - self._last_viseme_at) <= 0.32:
                mt, st, tt, pt, et = (
                    self._mouth_target,
                    self._spread_target,
                    self._teeth_target,
                    self._pressed_target,
                    self._speech_energy_target,
                )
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
            target_light = 0.72 + 0.28 * self._speech_energy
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
                target_light = 0.65 + self._audio_level * 0.35
            elif self._state == "Thinking":
                step = 0.17
                target_light = 0.78
            elif self._state == "Executing":
                step = 0.19
                target_light = 0.90
            elif self._state == "Error":
                step = 0.11
                target_light = 0.78
            elif self._state == "Success":
                step = 0.14
                target_light = 0.88
            else:
                step = 0.052
                target_light = 0.44

        if self._state == "Thinking":
            tgt_bl, tgt_br, tgt_gx, tgt_gy = -2.0, 0.6, -1.4, -0.9
        elif self._state == "Speaking":
            tgt_bl = -1.1 * max(self._speech_energy, 0.3)
            tgt_br = -0.7 * max(self._speech_energy, 0.3)
            tgt_gx, tgt_gy = 0.0, 0.0
        elif self._state == "Listening":
            tgt_bl, tgt_br, tgt_gx, tgt_gy = -0.8, -0.8, 0.0, 0.0
        elif self._state == "Error":
            tgt_bl, tgt_br, tgt_gx, tgt_gy = 1.8, 1.8, 0.0, 0.4
        else:
            tgt_bl, tgt_br, tgt_gx, tgt_gy = 0.0, 0.0, 0.0, 0.0

        self._brow_l_dy += (tgt_bl - self._brow_l_dy) * 0.25
        self._brow_r_dy += (tgt_br - self._brow_r_dy) * 0.25
        self._gaze_dx += (tgt_gx - self._gaze_dx) * 0.22
        self._gaze_dy += (tgt_gy - self._gaze_dy) * 0.22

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
    def _extract_feathered_patch_rect(
        scaled: QPixmap,
        sw: int,
        sh: int,
        dpr: float,
        u0: float,
        v0: float,
        uw: float,
        vh: float,
        solid_r: float = 0.55,
    ) -> tuple[QPixmap, QRectF]:
        x0 = max(0, int(u0 * sw))
        y0 = max(0, int(v0 * sh))
        pw = max(6, int(uw * sw))
        ph = max(6, int(vh * sh))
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
        return crop, QRectF(u0, v0, uw, vh)

    def _geometry_metrics(self, w: float, h: float) -> tuple[float, float, float, float]:
        cx = w * 0.50
        podium_y = max(280.0, h - 42.0)
        sprite_top = 18.0
        sprite_h = max(240.0, podium_y - sprite_top + 6.0)
        halo_r = min(sprite_h * 0.44, w * 0.44, 224.0)
        cy = max(halo_r + 10.0, sprite_top + halo_r * 0.80)
        return cx, cy, halo_r, podium_y

    def _rebuild_stage_cache(self, width: int, height: int, dpr: float) -> None:
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = float(width), float(height)
        cx, cy, halo_r, podium_y = self._geometry_metrics(w, h)

        # 1. Intense Electric Cyan + Neon Blue Circular HUD Aura Behind Rocket
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        aura = QRadialGradient(QPointF(cx, cy), halo_r * 1.32)
        aura.setColorAt(0.0, QColor(0, 228, 255, 130))
        aura.setColorAt(0.45, QColor(8, 123, 255, 68))
        aura.setColorAt(0.82, QColor(0, 217, 255, 22))
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(aura)
        p.drawEllipse(QPointF(cx, cy), halo_r * 1.32, halo_r * 1.32)

        # Thick multi-pass blooming holographic HUD rings (matching bright cyan look in Image 1)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 217, 255, 115), 1.6))
        p.drawEllipse(QPointF(cx, cy), halo_r * 1.01, halo_r * 1.01)

        r_thick = halo_r * 0.89
        rect_t = QRectF(cx - r_thick, cy - r_thick, r_thick * 2, r_thick * 2)
        # Glow halo pass
        p.setPen(QPen(QColor(0, 217, 255, 95), 15.0, Qt.SolidLine, Qt.FlatCap))
        for sd, sp in [(42, 62), (124, 58), (208, 42), (-38, 62)]:
            p.drawArc(rect_t, sd * 16, sp * 16)
        # Main tube pass
        p.setPen(QPen(QColor(0, 232, 255, 225), 6.5, Qt.SolidLine, Qt.FlatCap))
        for sd, sp in [(42, 62), (124, 58), (208, 42), (-38, 62)]:
            p.drawArc(rect_t, sd * 16, sp * 16)
        # Hot white core pass
        p.setPen(QPen(QColor(235, 254, 255, 210), 1.6, Qt.SolidLine, Qt.FlatCap))
        for sd, sp in [(50, 44), (132, 42), (214, 30), (-28, 44)]:
            p.drawArc(rect_t, sd * 16, sp * 16)

        p.setPen(QPen(QColor(8, 123, 255, 195), 2.2, Qt.DashLine))
        p.drawEllipse(QPointF(cx, cy), halo_r * 0.78, halo_r * 0.78)

        # Degree ruler ticks around HUD
        r_tick_in = halo_r * 0.925
        r_tick_out = halo_r * 0.98
        for deg in range(0, 360, 8):
            rad = math.radians(deg)
            is_card = deg % 40 == 0
            p.setPen(QPen(QColor(145, 248, 255, 220 if is_card else 105), 2.0 if is_card else 1.0))
            p.drawLine(
                QPointF(cx + math.cos(rad) * r_tick_in, cy + math.sin(rad) * r_tick_in),
                QPointF(cx + math.cos(rad) * r_tick_out, cy + math.sin(rad) * r_tick_out),
            )

        # Flanking micro radar target + safe non-clipped telemetry callout boxes
        if self._quality != "low" and (w * 0.5 - halo_r) >= 48.0:
            mr_cx = min(w - 30.0, cx + halo_r * 1.04)
            mr_cy = cy - halo_r * 0.58
            p.setPen(QPen(QColor(0, 232, 255, 205), 1.8))
            p.setBrush(QColor(3, 14, 30, 195))
            p.drawEllipse(QPointF(mr_cx, mr_cy), 22.0, 22.0)
            p.drawEllipse(QPointF(mr_cx, mr_cy), 13.0, 13.0)
            p.drawEllipse(QPointF(mr_cx, mr_cy), 5.0, 5.0)
            p.drawLine(QPointF(cx + halo_r * 0.85, cy - halo_r * 0.42), QPointF(mr_cx - 18.0, mr_cy + 10.0))

            # Clean hairline futuristic callout ticks & micro telemetry text (matching 1080p HUD delicacy)
            max_bx = max(12.0, cx - halo_r * 0.86)
            if max_bx >= 76.0:
                tx = max(12.0, max_bx - 82.0)
                f_hud = QFont("Segoe UI", 7, QFont.DemiBold)
                f_hud.setLetterSpacing(QFont.AbsoluteSpacing, 0.8)
                p.setFont(f_hud)
                for by, tag, sub, ty_join in [
                    (cy - halo_r * 0.66, "CORE // 01", "ONLINE", cy - halo_r * 0.40),
                    (cy - halo_r * 0.08, "OPTIC SYNC", "ACTIVE", cy),
                ]:
                    p.setPen(QColor("#A8F2FF"))
                    p.drawText(QRectF(tx, by, 68.0, 12.0), Qt.AlignLeft | Qt.AlignVCenter, tag)
                    p.setPen(QColor(0, 217, 255, 160))
                    p.drawText(QRectF(tx, by + 11.0, 68.0, 10.0), Qt.AlignLeft | Qt.AlignVCenter, sub)
                    p.setPen(QPen(QColor(0, 217, 255, 130), 0.9))
                    p.drawLine(QPointF(tx, by + 11.0), QPointF(tx + 62.0, by + 11.0))
                    p.drawLine(QPointF(tx + 62.0, by + 11.0), QPointF(cx - halo_r * 0.85, ty_join))
        p.restore()

        # 2. 3D Metallic Futuristic Circular Command Platform / Podium Beneath Rocket's Boots
        plat_rx = min(w * 0.42, halo_r * 1.26)
        plat_ry = min(38.0, halo_r * 0.165)

        # Solid brushed metallic 3D tier drum under platform
        tier_h = 22.0
        tier_rect = QRectF(cx - plat_rx, podium_y - plat_ry, plat_rx * 2.0, plat_ry * 2.0 + tier_h)
        drum_grad = QLinearGradient(cx - plat_rx, podium_y, cx + plat_rx, podium_y)
        drum_grad.setColorAt(0.0, QColor("#040D1C"))
        drum_grad.setColorAt(0.25, QColor("#10294A"))
        drum_grad.setColorAt(0.50, QColor("#1E4C7A"))
        drum_grad.setColorAt(0.75, QColor("#10294A"))
        drum_grad.setColorAt(1.0, QColor("#040D1C"))
        p.setPen(QPen(QColor("#00D9FF"), 1.6))
        p.setBrush(drum_grad)
        p.drawRoundedRect(
            QRectF(cx - plat_rx * 0.96, podium_y - 2.0, plat_rx * 1.92, tier_h),
            plat_rx * 0.35,
            10.0,
        )

        # Glowing segmented side louvers around metallic drum
        p.setPen(QPen(QColor("#00F0FF"), 2.2))
        for frac in (-0.80, -0.62, -0.44, -0.26, 0.26, 0.44, 0.62, 0.80):
            lx = cx + frac * plat_rx * 0.90
            p.drawLine(QPointF(lx, podium_y + 4.0), QPointF(lx, podium_y + tier_h - 6.0))

        # Top holographic metallic disc surface where boots plant
        top_g = QRadialGradient(QPointF(cx, podium_y), plat_rx)
        top_g.setColorAt(0.0, QColor(145, 248, 255, 225))
        top_g.setColorAt(0.45, QColor(8, 123, 255, 165))
        top_g.setColorAt(0.85, QColor(4, 24, 52, 235))
        top_g.setColorAt(1.0, QColor(2, 10, 24, 245))
        p.setPen(QPen(QColor("#5EEFFF"), 2.4))
        p.setBrush(top_g)
        p.drawEllipse(QPointF(cx, podium_y), plat_rx, plat_ry)

        # Additive concentric neon plasma rings on platform top
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)
        for sc, lw, col in [
            (1.02, 4.5, QColor(0, 217, 255, 120)),
            (0.84, 2.6, QColor(180, 252, 255, 210)),
            (0.64, 2.0, QColor(0, 217, 255, 220)),
            (0.42, 1.8, QColor(255, 48, 79, 175)),
        ]:
            p.setPen(QPen(col, lw))
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * sc, plat_ry * sc)
        p.restore()

        # 3. Full-Body Tactical Rocket Character Standing Directly on Platform
        if not self._avatar_pixmap.isNull():
            if self._use_fullbody:
                sprite_top = 18.0
                target_h = max(220.0, (podium_y + 10.0) - sprite_top)
                target_w = target_h * (self._avatar_pixmap.width() / max(1.0, float(self._avatar_pixmap.height())))
                sw = max(16, int(round(target_w * dpr)))
                sh = max(16, int(round(target_h * dpr)))
                scaled = self._avatar_pixmap.scaled(sw, sh, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                scaled.setDevicePixelRatio(dpr)

                sx0 = cx - target_w * 0.50
                sy0 = sprite_top
                self._sprite_rect = QRectF(sx0, sy0, target_w, target_h)

                # Extract facial patches using exact measured coordinates on full-body sprite
                self._jaw_pix, self._jaw_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.415, 0.295, 0.115, 0.032, solid_r=0.52
                )
                self._cheek_l_pix, self._cheek_l_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.388, 0.264, 0.052, 0.028, solid_r=0.45
                )
                self._cheek_r_pix, self._cheek_r_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.510, 0.264, 0.052, 0.028, solid_r=0.45
                )
                self._brow_l_pix, self._brow_l_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.358, 0.198, 0.064, 0.022, solid_r=0.50
                )
                self._brow_r_pix, self._brow_r_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.522, 0.196, 0.064, 0.022, solid_r=0.50
                )
                p.drawPixmap(self._sprite_rect, scaled, QRectF(scaled.rect()))
            else:
                img_r = halo_r * 1.10
                px_size = max(16, int(round(img_r * 2.0 * dpr)))
                scaled = self._avatar_pixmap.scaled(px_size, px_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                scaled.setDevicePixelRatio(dpr)
                target_rect = QRectF(cx - img_r, cy - img_r, img_r * 2.0, img_r * 2.0)
                self._sprite_rect = target_rect
                p.drawPixmap(target_rect, scaled, QRectF(scaled.rect()))

        # 4. Iconic Wide Chamfered Holographic Shield Banner aligned cleanly over shins above boots
        if self._use_fullbody and not self._sprite_rect.isNull():
            sr = self._sprite_rect
            banner_top = sr.y() + sr.height() * 0.742
            banner_h = max(62.0, sr.height() * 0.172)
            banner_w = min(410.0, max(340.0, sr.width() * 1.15), w * 0.86)
        else:
            banner_w = min(380.0, w * 0.82)
            banner_h = 72.0
            banner_top = podium_y - banner_h - 16.0
        cham = 22.0
        banner_poly = QPolygonF([
            QPointF(cx - banner_w * 0.5 + cham, banner_top),
            QPointF(cx + banner_w * 0.5 - cham, banner_top),
            QPointF(cx + banner_w * 0.5, banner_top + banner_h * 0.5),
            QPointF(cx + banner_w * 0.5 - cham, banner_top + banner_h),
            QPointF(cx - banner_w * 0.5 + cham, banner_top + banner_h),
            QPointF(cx - banner_w * 0.5, banner_top + banner_h * 0.5),
        ])
        b_bg = QLinearGradient(cx, banner_top, cx, banner_top + banner_h)
        b_bg.setColorAt(0.0, QColor(4, 22, 50, 232))
        b_bg.setColorAt(0.5, QColor(2, 13, 32, 238))
        b_bg.setColorAt(1.0, QColor(4, 22, 48, 232))
        p.setBrush(b_bg)
        p.setPen(QPen(QColor(0, 228, 255, 110), 8.0))
        p.drawPolygon(banner_poly)
        p.setPen(QPen(QColor("#00E5FF"), 2.4))
        p.drawPolygon(banner_poly)
        p.setPen(QPen(QColor("#E8FCFF"), 1.0))
        p.drawPolygon(banner_poly)

        # Title: RACCOON AI (centered vertically inside banner shield)
        p.setPen(QColor("#FFFFFF"))
        f_title = QFont("Segoe UI", 22, QFont.Black)
        f_title.setLetterSpacing(QFont.AbsoluteSpacing, 2.4)
        p.setFont(f_title)
        title_y = banner_top + max(6.0, (banner_h - 56.0) * 0.42)
        p.drawText(QRectF(cx - banner_w * 0.46, title_y, banner_w * 0.92, 34.0), Qt.AlignCenter, "RACCOON AI")

        sub_y = title_y + 42.0
        p.setPen(QPen(QColor(0, 228, 255, 195), 1.4))
        p.drawLine(QPointF(cx - banner_w * 0.36, sub_y), QPointF(cx - banner_w * 0.22, sub_y))
        p.drawLine(QPointF(cx + banner_w * 0.22, sub_y), QPointF(cx + banner_w * 0.36, sub_y))

        p.setPen(QColor("#BCEFFF"))
        f_sub = QFont("Segoe UI", 9, QFont.Bold)
        f_sub.setLetterSpacing(QFont.AbsoluteSpacing, 2.6)
        p.setFont(f_sub)
        p.drawText(QRectF(cx - banner_w * 0.44, sub_y - 9.0, banner_w * 0.88, 18.0), Qt.AlignCenter, "YOUR AI ASSISTANT")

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
        if self._use_fullbody and not self._sprite_rect.isNull():
            self._paint_face_expressions(p, self._sprite_rect)

    def _paint_state_lighting(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        halo_r: float,
        podium_y: float,
        w: float,
    ) -> None:
        """Render state-reactive rotating arcs, platform aura waves & drifting embers."""
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.8)
        le = self._light_energy

        p.setBrush(Qt.NoBrush)
        deg_cw = int((self._phase * (44.0 if self._state in ("Thinking", "Executing") else 24.0)) % 360.0)
        deg_ccw = int((-self._phase * (50.0 if self._state in ("Thinking", "Executing") else 28.0)) % 360.0)

        if self._state == "Error":
            cyan_a, red_a = 68, int(180 + 75 * pulse)
        elif self._state == "Listening":
            cyan_a, red_a = int(170 + 80 * max(pulse, self._audio_level)), 48
        elif self._state == "Speaking":
            cyan_a = int(155 + 95 * max(self._speech_energy, self._mouth_open))
            red_a = int(95 + 100 * self._speech_energy)
        elif self._state in ("Thinking", "Executing", "Success"):
            cyan_a, red_a = int(170 + 80 * pulse), int(80 + 60 * (1.0 - pulse))
        else:
            cyan_a, red_a = int(125 + 45 * pulse), 48

        for r_mult, start_d, span_d, col, pw in [
            (0.92, deg_cw, 62, QColor(0, 232, 255, cyan_a), 3.2),
            (0.92, (deg_cw + 180) % 360, 62, QColor(8, 138, 255, cyan_a), 2.8),
            (0.99, deg_ccw, 42, QColor(145, 250, 255, int(cyan_a * 0.85)), 2.0),
            (0.99, (deg_ccw + 180) % 360, 36, QColor(255, 48, 79, red_a), 2.2),
        ]:
            rr = halo_r * r_mult
            p.setPen(QPen(col, pw, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(cx - rr, cy - rr, rr * 2, rr * 2), start_d * 16, span_d * 16)

        if self._state == "Listening":
            prog = (self._phase * 0.25) % 1.0
            wr = halo_r * (0.86 + 0.16 * prog)
            wa = int((1.0 - prog) * (115 + 115 * max(0.35, self._audio_level)))
            p.setPen(QPen(QColor(0, 229, 255, wa), 2.6))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._exec_burst > 0.02:
            wr = halo_r * (0.86 + 0.20 * (1.0 - self._exec_burst))
            wa = int(self._exec_burst * 220)
            p.setPen(QPen(QColor(0, 240, 255, wa), 3.4))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._success_pulse > 0.02:
            wr = halo_r * (0.88 + 0.16 * (1.0 - self._success_pulse))
            wa = int(self._success_pulse * 215)
            p.setPen(QPen(QColor(0, 245, 196, wa), 3.0))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._state == "Error" or self._error_pulse > 0.05:
            ea = int(max(0.45 if self._state == "Error" else 0.0, self._error_pulse) * 205)
            p.setPen(QPen(QColor(255, 48, 79, ea), 3.2))
            p.drawEllipse(QPointF(cx, cy), halo_r * 0.94, halo_r * 0.94)

        if self._state in ("Speaking", "Listening") and self._quality != "low":
            plat_rx = min(w * 0.42, halo_r * 1.26)
            plat_ry = min(38.0, halo_r * 0.165)
            react = max(self._audio_level, self._speech_energy, self._mouth_open)
            p.setPen(QPen(QColor(0, 240, 255, int(85 + 145 * react)), 2.6))
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * (0.92 + 0.08 * react), plat_ry * (0.92 + 0.08 * react))

        p.setPen(Qt.NoPen)
        p_limit = 5 if self._quality == "low" else (12 if self._quality == "balanced" else len(self._particle_seeds))
        for sx_f, sy_f, sr, seed, is_red in self._particle_seeds[:p_limit]:
            rise = ((self._phase * 0.045 + seed * 0.17) % 0.16) - 0.08
            sway = math.sin(self._phase * 0.65 + seed) * 4.5
            px = cx + sx_f * halo_r + sway
            py = cy + (sy_f - rise) * halo_r
            twinkle = 0.55 + 0.45 * math.sin(self._phase * 1.4 + seed)
            base_c = QColor(255, 48, 79, int(180 * twinkle * le + 45)) if is_red else QColor(0, 228, 255, int(210 * twinkle * le + 60))
            p.setBrush(base_c)
            p.drawEllipse(QPointF(px, py), sr * 1.9, sr * 1.9)
            p.setBrush(QColor(255, 255, 255, int(195 * twinkle)))
            p.drawEllipse(QPointF(px, py), sr * 0.78, sr * 0.78)
        p.restore()

    def _paint_face_expressions(self, p: QPainter, sr: QRectF) -> None:
        """Overlay natural blinking, gaze glints, brow motion, cheeks & Viseme lip-sync onto full-body sprite."""
        sw, sh = sr.width(), sr.height()
        sx0, sy0 = sr.x(), sr.y()

        def _uv_rect(uv: QRectF, dx: float = 0.0, dy: float = 0.0) -> QRectF:
            return QRectF(sx0 + uv.x() * sw + dx, sy0 + uv.y() * sh + dy, uv.width() * sw, uv.height() * sh)

        for brow_pix, brow_uv, dy in [
            (self._brow_l_pix, self._brow_l_uv, self._brow_l_dy),
            (self._brow_r_pix, self._brow_r_uv, self._brow_r_dy),
        ]:
            if brow_pix is not None and abs(dy) > 0.15:
                p.drawPixmap(_uv_rect(brow_uv, 0.0, dy), brow_pix, QRectF(brow_pix.rect()))

        cheek_dx = self._spread_x * 1.4
        cheek_dy = -self._mouth_open * 1.0 - max(0.0, self._spread_x) * 0.9
        if abs(cheek_dx) > 0.15 or abs(cheek_dy) > 0.15:
            if self._cheek_l_pix is not None:
                p.drawPixmap(_uv_rect(self._cheek_l_uv, -cheek_dx, cheek_dy), self._cheek_l_pix, QRectF(self._cheek_l_pix.rect()))
            if self._cheek_r_pix is not None:
                p.drawPixmap(_uv_rect(self._cheek_r_uv, cheek_dx, cheek_dy), self._cheek_r_pix, QRectF(self._cheek_r_pix.rect()))

        eye_centers = [
            (sx0 + self._FB_EYE_L[0] * sw, sy0 + self._FB_EYE_L[1] * sh),
            (sx0 + self._FB_EYE_R[0] * sw, sy0 + self._FB_EYE_R[1] * sh),
        ]
        eye_rx = sw * 0.028
        eye_ry = sw * 0.018

        if self._blink > 0.04:
            p.setPen(Qt.NoPen)
            lid_col = QColor(10, 14, 24, int(235 * min(1.0, self._blink * 1.15)))
            for ex, ey in eye_centers:
                lid_h = eye_ry * 1.9 * self._blink
                p.setBrush(lid_col)
                p.drawEllipse(QPointF(ex, ey - eye_ry * 0.2), eye_rx * 1.15, max(1.5, lid_h))
                p.setPen(QPen(QColor(35, 48, 68, int(190 * self._blink)), 1.2))
                p.drawArc(QRectF(ex - eye_rx, ey - eye_ry * 0.4, eye_rx * 2.0, max(2.0, lid_h * 1.2)), 180 * 16, 180 * 16)
                p.setPen(Qt.NoPen)
        else:
            glint_alpha = 155 if self._state in ("Listening", "Speaking", "Thinking") else 82
            p.setPen(Qt.NoPen)
            for ex, ey in eye_centers:
                gx = ex + self._gaze_dx
                gy = ey + self._gaze_dy
                p.setBrush(QColor(255, 48, 79, int(glint_alpha * 0.65)))
                p.drawEllipse(QPointF(gx, gy), sw * 0.009, sw * 0.009)
                p.setBrush(QColor(255, 235, 240, glint_alpha))
                p.drawEllipse(QPointF(gx - sw * 0.003, gy - sw * 0.003), sw * 0.0035, sw * 0.0035)

        mx = sx0 + self._FB_MOUTH[0] * sw
        my = sy0 + self._FB_MOUTH[1] * sh
        open_y = self._mouth_open
        spread = self._spread_x
        teeth = self._teeth
        pressed = self._pressed

        if pressed > 0.20 and open_y < 0.14:
            p.setPen(QPen(QColor(8, 3, 6, int(195 * pressed)), 2.2, Qt.SolidLine, Qt.RoundCap))
            hw = sw * (0.035 * (1.0 + 0.12 * spread))
            p.drawLine(QPointF(mx - hw, my + 0.8), QPointF(mx + hw, my + 0.8))
        elif open_y > 0.02:
            jaw_drop = open_y * sh * 0.022
            cav_rx = sw * max(0.020, 0.036 * (1.0 + 0.34 * spread))
            cav_ry = max(1.6, jaw_drop * 0.72)

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(16, 4, 8, 248))
            p.drawEllipse(QPointF(mx, my + jaw_drop * 0.34), cav_rx, cav_ry)

            if teeth > 0.24 and open_y > 0.12:
                tooth_w = cav_rx * 1.25
                tooth_h = max(1.4, min(cav_ry * 0.55, sh * 0.006 * teeth))
                p.setBrush(QColor(235, 245, 255, int(205 * min(1.0, teeth))))
                p.drawRoundedRect(QRectF(mx - tooth_w * 0.5, my + jaw_drop * 0.06, tooth_w, tooth_h), 1.8, 1.8)

            if open_y > 0.32:
                p.setBrush(QColor(168, 44, 66, int(115 * open_y)))
                p.drawEllipse(QPointF(mx, my + jaw_drop * 0.58), cav_rx * 0.55, cav_ry * 0.38)

            if self._jaw_pix is not None:
                p.drawPixmap(_uv_rect(self._jaw_uv, 0.0, jaw_drop), self._jaw_pix, QRectF(self._jaw_pix.rect()))


RocketHologramStage = AssistantOrbWidget
