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

    # Exact landmark coordinates on 1176x1510 rocket_fullbody_hd.png (H_ratio = 0.888)
    _FB_EYE_L = (0.384, 0.265)
    _FB_EYE_R = (0.562, 0.262)
    _FB_MOUTH = (0.470, 0.333)
    _FB_GOGGLE_L = (0.365, 0.148)
    _FB_GOGGLE_R = (0.565, 0.144)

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
        fb_holo_path = assets_dir / "rocket_hologram_hd.png"
        fb_hd_path = assets_dir / "rocket_fullbody_hd.png"
        fb_path = (
            fb_holo_path
            if fb_holo_path.exists()
            else (fb_hd_path if fb_hd_path.exists() else (assets_dir / "rocket_fullbody.png"))
        )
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
        self._emotion = "neutral"
        self._head_tilt_deg = 0.0
        self._breath_y = 0.0
        self._next_glance_at = now_t + random.uniform(2.5, 5.0)
        self._glance_target = (0.0, 0.0)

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
            interval = 33 if self._state == "Speaking" else 55
        elif self._quality == "high":
            interval = 18 if self._state == "Speaking" else 28
        else:
            interval = 22 if self._state == "Speaking" else 34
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

    def set_emotion(self, emotion: str) -> None:
        """Set Rocket's active facial expression ('neutral', 'sarcastic', 'angry', 'laughing', 'excited', 'confused', 'surprised', 'sigh', 'normal')."""
        self._emotion = (emotion or "neutral").strip().lower()
        if self.isVisible():
            self.update()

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
            step = 0.14
            since_v = now - self._last_viseme_at
            if since_v <= 0.22:
                mt, st, tt, pt, et = (
                    self._mouth_target,
                    self._spread_target,
                    self._teeth_target,
                    self._pressed_target,
                    self._speech_energy_target,
                )
            elif since_v <= 0.45:
                # Brief inter-word pause: settle softly instead of inventing fake sine flapping
                mt, st, tt, pt, et = 0.05, 0.0, 0.0, 0.0, 0.18
            else:
                mt, st, tt, pt, et = 0.0, 0.0, 0.0, 0.0, 0.05
            self._mouth_open += (mt - self._mouth_open) * 0.72
            self._spread_x += (st - self._spread_x) * 0.65
            self._teeth += (tt - self._teeth) * 0.68
            self._pressed += (pt - self._pressed) * 0.72
            self._speech_energy += (et - self._speech_energy) * 0.55
            target_light = 0.72 + 0.28 * self._speech_energy
        else:
            self._mouth_open *= 0.50
            self._spread_x *= 0.50
            self._teeth *= 0.50
            self._pressed *= 0.50
            self._speech_energy *= 0.50
            if self._mouth_open < 0.01:
                self._mouth_open = 0.0
            if abs(self._spread_x) < 0.01:
                self._spread_x = 0.0

            if self._state == "Listening":
                step = 0.10 + self._audio_level * 0.07
                target_light = 0.65 + self._audio_level * 0.35
            elif self._state == "Thinking":
                step = 0.14
                target_light = 0.78
            elif self._state == "Executing":
                step = 0.16
                target_light = 0.90
            elif self._state == "Error":
                step = 0.10
                target_light = 0.78
            elif self._state == "Success":
                step = 0.12
                target_light = 0.88
            else:
                step = 0.045
                target_light = 0.44

        # Natural idle micro-glances
        if now >= self._next_glance_at:
            if self._state == "Idle":
                self._glance_target = (random.uniform(-1.3, 1.3), random.uniform(-0.8, 0.6))
            elif self._state == "Speaking":
                self._glance_target = (random.uniform(-0.9, 0.9), random.uniform(-0.5, 0.4))
            else:
                self._glance_target = (0.0, 0.0)
            self._next_glance_at = now + random.uniform(2.6, 5.4)

        emo = self._emotion if self._state == "Speaking" else ("angry" if self._state == "Error" else "neutral")
        tgt_tilt = 0.0
        if self._state == "Thinking":
            tgt_bl, tgt_br, tgt_gx, tgt_gy = -2.0, 0.6, -1.4, -0.9
            tgt_tilt = -1.1
        elif emo == "sarcastic":
            tgt_bl, tgt_br = -2.5, 0.8
            tgt_gx, tgt_gy = self._glance_target
            tgt_tilt = 1.2
        elif emo in ("angry", "annoyed"):
            tgt_bl, tgt_br = 2.0, 2.0
            tgt_gx, tgt_gy = (0.0, 0.2)
            tgt_tilt = -0.8
        elif emo in ("laughing", "excited", "surprised"):
            tgt_bl, tgt_br = -2.2 * max(self._speech_energy, 0.55), -2.2 * max(self._speech_energy, 0.55)
            tgt_gx, tgt_gy = self._glance_target
            tgt_tilt = 0.8 * math.sin(self._phase * 1.4)
        elif emo == "confused":
            tgt_bl, tgt_br = -2.1, 0.5
            tgt_gx, tgt_gy = -1.1, -0.6
            tgt_tilt = 2.2
        elif emo == "sigh":
            tgt_bl, tgt_br = 1.1, 1.1
            tgt_gx, tgt_gy = (0.0, 0.6)
            tgt_tilt = -0.6
        elif self._state == "Speaking":
            tgt_bl = -1.1 * max(self._speech_energy, 0.3)
            tgt_br = -0.7 * max(self._speech_energy, 0.3)
            tgt_gx, tgt_gy = self._glance_target
            tgt_tilt = 0.55 * math.sin(self._phase * 0.9)
        elif self._state == "Listening":
            tgt_bl, tgt_br, tgt_gx, tgt_gy = -0.8, -0.8, 0.0, 0.0
            tgt_tilt = 0.6
        else:
            tgt_bl, tgt_br = 0.0, 0.0
            tgt_gx, tgt_gy = self._glance_target
            tgt_tilt = 0.35 * math.sin(self._phase * 0.32)

        self._brow_l_dy += (tgt_bl - self._brow_l_dy) * 0.26
        self._brow_r_dy += (tgt_br - self._brow_r_dy) * 0.26
        self._gaze_dx += (tgt_gx - self._gaze_dx) * 0.18
        self._gaze_dy += (tgt_gy - self._gaze_dy) * 0.18
        self._head_tilt_deg += (tgt_tilt - self._head_tilt_deg) * 0.15
        self._breath_y = math.sin(self._phase * 0.48) * (1.2 if self._state == "Idle" else 0.7)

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
        podium_y = max(280.0, h - 72.0)
        sprite_top = 10.0
        sprite_h = max(230.0, podium_y - sprite_top + 6.0)
        halo_r = min(sprite_h * 0.45, w * 0.46, 290.0)
        cy = max(halo_r + 10.0, sprite_top + halo_r * 0.86)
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

        # 1. Atmospheric Hologram Aura Behind Rocket (Clean dark obsidian behind ears & shoulders, no cluttered reticles)
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        aura = QRadialGradient(QPointF(cx, cy), halo_r * 1.42)
        aura.setColorAt(0.0, QColor(0, 224, 255, 118))
        aura.setColorAt(0.42, QColor(8, 123, 255, 58))
        aura.setColorAt(0.78, QColor(0, 217, 255, 18))
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(aura)
        p.drawEllipse(QPointF(cx, cy), halo_r * 1.42, halo_r * 1.32)
        p.restore()

        # 2. Heavy 3D Brushed-Chrome Cylindrical Pedestal Base Beneath Rocket
        plat_rx = min(w * 0.42, max(220.0, halo_r * 1.12))
        plat_ry = min(34.0, halo_r * 0.145)

        tier_h = 40.0
        # Outer base chrome skirt & bevelled dark gunmetal drum
        drum_rect = QRectF(cx - plat_rx * 1.04, podium_y - 2.0, plat_rx * 2.08, plat_ry * 1.4 + tier_h)
        drum_grad = QLinearGradient(drum_rect.left(), podium_y, drum_rect.right(), podium_y)
        drum_grad.setColorAt(0.0, QColor("#040B16"))
        drum_grad.setColorAt(0.16, QColor("#18324E"))
        drum_grad.setColorAt(0.36, QColor("#41729F"))
        drum_grad.setColorAt(0.50, QColor("#82B8DE"))
        drum_grad.setColorAt(0.64, QColor("#41729F"))
        drum_grad.setColorAt(0.84, QColor("#18324E"))
        drum_grad.setColorAt(1.0, QColor("#040B16"))
        p.setPen(QPen(QColor(0, 217, 255, 210), 1.8))
        p.setBrush(drum_grad)
        p.drawRoundedRect(
            QRectF(cx - plat_rx * 1.02, podium_y, plat_rx * 2.04, tier_h),
            plat_rx * 0.36,
            15.0,
        )

        # Machined brushed metallic vertical louvers on the pedestal skirt
        for frac in (-0.86, -0.72, -0.58, -0.44, -0.30, 0.30, 0.44, 0.58, 0.72, 0.86):
            lx = cx + frac * plat_rx * 0.94
            p.setPen(QPen(QColor(5, 14, 28, 225), 3.4))
            p.drawLine(QPointF(lx, podium_y + 4.0), QPointF(lx, podium_y + tier_h - 4.0))
            p.setPen(QPen(QColor(0, 232, 255, 180), 1.5))
            p.drawLine(QPointF(lx + 1.6, podium_y + 6.0), QPointF(lx + 1.6, podium_y + tier_h - 6.0))

        # Top metallic disc surface & glowing bright electric cyan lens core
        top_g = QRadialGradient(QPointF(cx, podium_y), plat_rx)
        top_g.setColorAt(0.0, QColor(215, 254, 255, 245))
        top_g.setColorAt(0.28, QColor(0, 232, 255, 210))
        top_g.setColorAt(0.60, QColor(8, 123, 255, 140))
        top_g.setColorAt(0.86, QColor(12, 34, 62, 235))
        top_g.setColorAt(1.0, QColor(4, 14, 28, 250))
        p.setPen(QPen(QColor("#8FF7FF"), 2.6))
        p.setBrush(top_g)
        p.drawEllipse(QPointF(cx, podium_y), plat_rx, plat_ry)

        # Additive glowing concentric neon cyan rings on pedestal deck
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)
        for sc, lw, col in [
            (1.08, 4.0, QColor(0, 217, 255, 130)),
            (0.90, 2.8, QColor(190, 253, 255, 235)),
            (0.72, 2.2, QColor(0, 217, 255, 225)),
            (0.50, 2.0, QColor(95, 245, 255, 195)),
        ]:
            p.setPen(QPen(col, lw))
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * sc, plat_ry * sc)
        p.restore()

        # 3. Full-Body Glowing Hologram Rocket Character Standing Above/Into Pedestal
        if not self._avatar_pixmap.isNull():
            if self._use_fullbody:
                sprite_top = 10.0
                target_h = max(230.0, (podium_y + 8.0) - sprite_top)
                target_w = target_h * (self._avatar_pixmap.width() / max(1.0, float(self._avatar_pixmap.height())))
                sw = max(16, int(round(target_w * dpr)))
                sh = max(16, int(round(target_h * dpr)))
                scaled = self._avatar_pixmap.scaled(sw, sh, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                scaled.setDevicePixelRatio(dpr)

                sx0 = cx - target_w * 0.50
                sy0 = sprite_top
                self._sprite_rect = QRectF(sx0, sy0, target_w, target_h)

                # Extract facial patches matching rocket_hologram_hd.png normalized coords (1176x1510)
                self._jaw_pix, self._jaw_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.415, 0.332, 0.115, 0.036, solid_r=0.52
                )
                self._cheek_l_pix, self._cheek_l_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.388, 0.297, 0.052, 0.031, solid_r=0.45
                )
                self._cheek_r_pix, self._cheek_r_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.510, 0.297, 0.052, 0.031, solid_r=0.45
                )
                self._brow_l_pix, self._brow_l_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.358, 0.223, 0.064, 0.025, solid_r=0.50
                )
                self._brow_r_pix, self._brow_r_uv = self._extract_feathered_patch_rect(
                    scaled, sw, sh, dpr, 0.522, 0.221, 0.064, 0.025, solid_r=0.50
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

        # 4. Signature Translucent Chamfered Hexagon Hologram Prism Emitter Rising From Pedestal Lens (Clean, ZERO text)
        p.save()
        prism_top_y = podium_y - max(96.0, halo_r * 0.41)
        prism_mid_y = podium_y - max(56.0, halo_r * 0.24)
        prism_bot_y = podium_y - 2.0
        half_top = min(w * 0.35, max(155.0, halo_r * 0.76))
        half_mid = half_top * 1.18
        half_bot = half_top * 0.58

        # Holographic projection light cone fanning upward into the hexagon panel
        cone = QPolygonF([
            QPointF(cx - half_mid, prism_mid_y),
            QPointF(cx + half_mid, prism_mid_y),
            QPointF(cx + half_bot, prism_bot_y),
            QPointF(cx - half_bot, prism_bot_y),
        ])
        cone_g = QLinearGradient(cx, prism_mid_y, cx, prism_bot_y)
        cone_g.setColorAt(0.0, QColor(0, 217, 255, 28))
        cone_g.setColorAt(0.55, QColor(0, 228, 255, 108))
        cone_g.setColorAt(1.0, QColor(165, 252, 255, 185))
        p.setPen(Qt.NoPen)
        p.setBrush(cone_g)
        p.drawPolygon(cone)

        # Clean empty translucent chamfered hexagon glass hologram shield
        hex_poly = QPolygonF([
            QPointF(cx - half_top, prism_top_y),
            QPointF(cx + half_top, prism_top_y),
            QPointF(cx + half_mid, prism_mid_y),
            QPointF(cx + half_bot * 1.45, prism_bot_y - 8.0),
            QPointF(cx - half_bot * 1.45, prism_bot_y - 8.0),
            QPointF(cx - half_mid, prism_mid_y),
        ])
        hex_g = QLinearGradient(cx, prism_top_y, cx, prism_bot_y)
        hex_g.setColorAt(0.0, QColor(4, 24, 54, 175))
        hex_g.setColorAt(0.48, QColor(0, 145, 240, 86))
        hex_g.setColorAt(1.0, QColor(0, 232, 255, 165))
        p.setBrush(hex_g)
        p.drawPolygon(hex_poly)

        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 228, 255, 145), 6.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolygon(hex_poly)
        p.setPen(QPen(QColor(210, 253, 255, 245), 2.1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolygon(hex_poly)
        p.restore()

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
            p.save()
            pivot = QPointF(self._sprite_rect.center().x(), self._sprite_rect.y() + self._sprite_rect.height() * 0.38)
            p.translate(pivot.x(), pivot.y() + self._breath_y)
            p.rotate(self._head_tilt_deg * 0.35)
            p.translate(-pivot.x(), -pivot.y())
            self._paint_face_expressions(p, self._sprite_rect)
            p.restore()

    def _paint_state_lighting(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        halo_r: float,
        podium_y: float,
        w: float,
    ) -> None:
        """Render clean pedestal emitter waves, state-reactive cyan aura pulses & floating holo sparks."""
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.8)
        le = self._light_energy
        plat_rx = min(w * 0.44, max(210.0, halo_r * 1.15))
        plat_ry = min(38.0, halo_r * 0.165)

        p.setBrush(Qt.NoBrush)
        if self._state == "Listening":
            prog = (self._phase * 0.28) % 1.0
            rx = plat_rx * (0.65 + 0.55 * prog)
            ry = plat_ry * (0.65 + 0.55 * prog)
            wa = int((1.0 - prog) * (135 + 115 * max(0.35, self._audio_level)))
            p.setPen(QPen(QColor(0, 232, 255, wa), 2.8))
            p.drawEllipse(QPointF(cx, podium_y), rx, ry)
        elif self._state == "Thinking":
            prog = (self._phase * 0.35) % 1.0
            scan_y = (podium_y - halo_r * 0.35) - prog * (halo_r * 1.15)
            p.setPen(QPen(QColor(135, 250, 255, int(125 * (1.0 - prog))), 1.8))
            p.drawLine(QPointF(cx - halo_r * 0.55, scan_y), QPointF(cx + halo_r * 0.55, scan_y))
        elif self._exec_burst > 0.02:
            rx = plat_rx * (0.85 + 0.35 * (1.0 - self._exec_burst))
            ry = plat_ry * (0.85 + 0.35 * (1.0 - self._exec_burst))
            p.setPen(QPen(QColor(120, 252, 255, int(self._exec_burst * 220)), 3.2))
            p.drawEllipse(QPointF(cx, podium_y), rx, ry)
        elif self._success_pulse > 0.02:
            rx = plat_rx * (0.88 + 0.30 * (1.0 - self._success_pulse))
            ry = plat_ry * (0.88 + 0.30 * (1.0 - self._success_pulse))
            p.setPen(QPen(QColor(0, 245, 210, int(self._success_pulse * 215)), 2.8))
            p.drawEllipse(QPointF(cx, podium_y), rx, ry)
        elif self._state == "Error" or self._error_pulse > 0.05:
            ea = int(max(0.55 if self._state == "Error" else 0.0, self._error_pulse) * 215)
            p.setPen(QPen(QColor(255, 48, 79, ea), 3.2))
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * 0.96, plat_ry * 0.96)

        if self._state in ("Speaking", "Listening") and self._quality != "low":
            react = max(self._audio_level, self._speech_energy, self._mouth_open)
            p.setPen(QPen(QColor(115, 248, 255, int(90 + 140 * react)), 2.5))
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * (0.90 + 0.10 * react), plat_ry * (0.90 + 0.10 * react))
            # Subtle reactive radial core boost
            cg = QRadialGradient(QPointF(cx, podium_y), plat_rx * 0.55)
            cg.setColorAt(0.0, QColor(180, 254, 255, int(70 + 110 * react)))
            cg.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(cg)
            p.drawEllipse(QPointF(cx, podium_y), plat_rx * 0.55, plat_ry * 0.85)

        # Clean upward floating electric-cyan hologram motes (pure Stark blue palette)
        p.setPen(Qt.NoPen)
        p_limit = 6 if self._quality == "low" else (12 if self._quality == "balanced" else len(self._particle_seeds))
        for sx_f, sy_f, sr, seed, _is_red in self._particle_seeds[:p_limit]:
            rise = ((self._phase * 0.045 + seed * 0.17) % 0.16) - 0.08
            sway = math.sin(self._phase * 0.65 + seed) * 4.5
            px = cx + sx_f * halo_r * 0.85 + sway
            py = cy + (sy_f - rise) * halo_r * 0.88
            twinkle = 0.55 + 0.45 * math.sin(self._phase * 1.4 + seed)
            p.setBrush(QColor(0, 228, 255, int(205 * twinkle * le + 55)))
            p.drawEllipse(QPointF(px, py), sr * 1.8, sr * 1.8)
            p.setBrush(QColor(225, 254, 255, int(195 * twinkle)))
            p.drawEllipse(QPointF(px, py), sr * 0.72, sr * 0.72)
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
            glint_alpha = 165 if self._state in ("Listening", "Speaking", "Thinking") else 95
            p.setPen(Qt.NoPen)
            for ex, ey in eye_centers:
                gx = ex + self._gaze_dx
                gy = ey + self._gaze_dy
                p.setBrush(QColor(0, 228, 255, int(glint_alpha * 0.65)))
                p.drawEllipse(QPointF(gx, gy), sw * 0.009, sw * 0.009)
                p.setBrush(QColor(225, 254, 255, glint_alpha))
                p.drawEllipse(QPointF(gx - sw * 0.003, gy - sw * 0.003), sw * 0.0035, sw * 0.0035)

        mx = sx0 + self._FB_MOUTH[0] * sw
        my = sy0 + self._FB_MOUTH[1] * sh
        open_y = self._mouth_open
        spread = self._spread_x
        teeth = self._teeth
        pressed = self._pressed

        if pressed > 0.20 and open_y < 0.14:
            p.setPen(QPen(QColor(4, 18, 42, int(205 * pressed)), 2.2, Qt.SolidLine, Qt.RoundCap))
            hw = sw * (0.036 * (1.0 + 0.10 * spread))
            p.drawLine(QPointF(mx - hw, my + 0.8), QPointF(mx + hw, my + 0.8))
        elif open_y > 0.02:
            jaw_drop = open_y * sh * 0.024
            # Distinct vowel/consonant shaping: rounded O/U (spread < 0) vs wide E/I/Laugh (spread > 0)
            round_factor = max(0.0, -spread)
            wide_factor = max(0.0, spread)
            cav_rx = sw * max(0.017, 0.035 * (1.0 + 0.38 * wide_factor - 0.36 * round_factor))
            cav_ry = max(1.6, jaw_drop * (0.70 + 0.22 * round_factor))

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(2, 14, 38, 246))
            p.drawEllipse(QPointF(mx, my + jaw_drop * 0.34), cav_rx, cav_ry)

            # Subtle lip contour rim for natural articulation
            p.setPen(QPen(QColor(0, 195, 245, 90), 1.0))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(mx, my + jaw_drop * 0.34), cav_rx, cav_ry)
            p.setPen(Qt.NoPen)

            if teeth > 0.22 and open_y > 0.10:
                tooth_w = cav_rx * 1.28
                tooth_h = max(1.4, min(cav_ry * 0.52, sh * 0.006 * teeth))
                p.setBrush(QColor(185, 248, 255, int(218 * min(1.0, teeth))))
                p.drawRoundedRect(QRectF(mx - tooth_w * 0.5, my + jaw_drop * 0.06, tooth_w, tooth_h), 1.8, 1.8)

            if open_y > 0.32:
                p.setBrush(QColor(0, 175, 245, int(118 * open_y)))
                p.drawEllipse(QPointF(mx, my + jaw_drop * 0.58), cav_rx * 0.56, cav_ry * 0.38)

            if self._jaw_pix is not None:
                p.drawPixmap(_uv_rect(self._jaw_uv, 0.0, jaw_drop), self._jaw_pix, QRectF(self._jaw_pix.rect()))
        elif self._emotion == "sarcastic":
            # Subtle asymmetrical smirk when sarcastic & resting
            p.setPen(QPen(QColor(0, 215, 255, 130), 1.5, Qt.SolidLine, Qt.RoundCap))
            hw = sw * 0.032
            p.drawLine(QPointF(mx - hw * 0.6, my + 0.6), QPointF(mx + hw, my - 1.2))


RocketHologramStage = AssistantOrbWidget
