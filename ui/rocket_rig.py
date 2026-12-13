"""Layered 2D Rocket Raccoon Character Rig, Phoneme-Viseme Mapper & Facial Expression Engine."""

from __future__ import annotations

import math
import random
import time
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)

# Named viseme presets:
# (open_y, spread_x, teeth, pressed, tongue, muzzle_flare, energy)
VISEME_SHAPES: dict[str, tuple[float, float, float, float, float, float, float]] = {
    "REST": (0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.05),
    "AA":   (0.92, 0.10, 0.35, 0.00, 0.00, 0.40, 0.96),
    "EE":   (0.44, 0.62, 0.78, 0.00, 0.00, 0.25, 0.80),
    "OO":   (0.56, -0.58, 0.08, 0.00, 0.00, -0.35, 0.84),
    "FF":   (0.18, 0.22, 0.95, 0.25, 0.00, 0.10, 0.56),
    "MBP":  (0.00, -0.08, 0.00, 1.00, 0.00, -0.15, 0.42),
    "TH":   (0.30, 0.20, 0.88, 0.00, 0.68, 0.12, 0.58),
    "L":    (0.38, 0.14, 0.52, 0.00, 0.82, 0.10, 0.66),
}

# Map Windows SAPI SPVISEME (0..21) -> named viseme
SAPI_TO_VISEME_NAME: dict[int, str] = {
    0: "REST",
    1: "AA",
    2: "AA",
    3: "OO",
    4: "EE",
    5: "AA",
    6: "EE",
    7: "OO",
    8: "OO",
    9: "AA",
    10: "OO",
    11: "AA",
    12: "AA",
    13: "OO",
    14: "L",
    15: "EE",
    16: "OO",
    17: "TH",
    18: "FF",
    19: "L",
    20: "AA",
    21: "MBP",
}


def text_to_viseme_sequence(text: str) -> list[tuple[str, float]]:
    """Convert spoken text into a lightweight (viseme_name, duration_s) phoneme timeline."""
    s = (text or "").lower()
    seq: list[tuple[str, float]] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        nxt = s[i + 1] if i + 1 < n else ""
        if ch in (" ", "\t", "\n"):
            seq.append(("REST", 0.04))
        elif ch in (",", ";", "—"):
            seq.append(("REST", 0.12))
        elif ch in (".", "!", "?"):
            seq.append(("REST", 0.20))
        elif ch == "t" and nxt == "h":
            seq.append(("TH", 0.075))
            i += 1
        elif ch in ("f", "v"):
            seq.append(("FF", 0.070))
        elif ch in ("m", "b", "p"):
            seq.append(("MBP", 0.068))
        elif ch == "l":
            seq.append(("L", 0.065))
        elif ch in ("o", "u", "w", "q"):
            seq.append(("OO", 0.082))
        elif ch in ("e", "i", "y"):
            seq.append(("EE", 0.078))
        elif ch == "a":
            seq.append(("AA", 0.088))
        elif ch.isalpha():
            seq.append(("EE" if ch in ("s", "z", "c") else "AA", 0.055))
        i += 1
    seq.append(("REST", 0.05))
    return seq


def _extract_feathered_patch(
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
    """Extract a smoothly feathered RGBA sprite layer patch from the scaled character image."""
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

    out = QPixmap(crop.size())
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.transparent)
    op = QPainter(out)
    op.drawPixmap(0, 0, crop)
    op.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    op.drawPixmap(0, 0, mask)
    op.end()
    return out, QRectF(u0, v0, uw, vh)


class RocketCharacterRig:
    """Shared layered 2D Rocket Raccoon character rig with phoneme lip-sync, muzzle & body motion."""

    # Exact normalized landmark coordinates on 1176x1510 rocket_hologram_hd.png / rocket_fullbody_hd.png
    _FB_EYE_L = (0.384, 0.265)
    _FB_EYE_R = (0.562, 0.262)
    _FB_MOUTH = (0.472, 0.344)

    def __init__(self) -> None:
        now = time.monotonic()
        self.state = "Idle"
        self.emotion = "neutral"
        self.viseme_name = "REST"
        self.phase = 0.0

        # Smoothly interpolated mouth/muzzle channels
        self.mouth_target = 0.0
        self.mouth_open = 0.0
        self.spread_target = 0.0
        self.spread_x = 0.0
        self.teeth_target = 0.0
        self.teeth = 0.0
        self.pressed_target = 0.0
        self.pressed = 0.0
        self.tongue_target = 0.0
        self.tongue = 0.0
        self.muzzle_flare_target = 0.0
        self.muzzle_flare = 0.0
        self.speech_energy_target = 0.0
        self.speech_energy = 0.0
        self.last_viseme_at = 0.0

        # Facial expression & eye state
        self.next_blink_at = now + random.uniform(2.8, 5.2)
        self.blink_started_at = 0.0
        self.blink = 0.0
        self.squint = 0.0
        self.brow_l_dy = 0.0
        self.brow_r_dy = 0.0
        self.gaze_dx = 0.0
        self.gaze_dy = 0.0
        self.next_glance_at = now + random.uniform(2.4, 4.8)
        self.glance_target = (0.0, 0.0)

        # Body, head, shoulder, ear & breathing motion
        self.head_tilt_deg = 0.0
        self.head_nod_y = 0.0
        self.breath_y = 0.0
        self.body_sway_x = 0.0
        self.ear_l_dy = 0.0
        self.ear_r_dy = 0.0
        self.next_ear_at = now + random.uniform(3.2, 6.5)
        self.ear_twitch_until = 0.0

        # Autonomous idle movement & natural walking state machine
        self.behavior: str = "resting"
        self._behavior_started_at: float = now
        self._behavior_duration: float = random.uniform(15.0, 38.0)
        self._next_behavior_at: float = now + self._behavior_duration
        self._last_behavior: str = "resting"
        self._rng = random.Random()

        self.walk_x: float = 0.0          # normalized offset (-0.10 .. +0.10 of sprite width)
        self.walk_y: float = 0.0          # normalized offset (-0.03 .. +0.03 of sprite height)
        self.walk_scale: float = 1.0      # subtle depth scale (0.96 .. 1.045)
        self.turn_yaw: float = 0.0        # -1.0 (left) .. +1.0 (right)
        self.walk_phase: float = 0.0      # gait cycle phase
        self.walk_blend: float = 0.0      # 0 = standing still, 1 = actively stepping
        self.stretch_amt: float = 0.0     # 0..1 gentle stretch
        self.tail_sway: float = 0.0
        self._step_tick_prev: float = now
        self._prev_walk_x: float = 0.0
        self._prev_walk_y: float = 0.0
        self._walk_dir_x: float = 1.0     # +1 right, -1 left for elliptical circle
        self._auto_look_dx: float = 0.0
        self._auto_look_tilt: float = 0.0
        self._auto_ear_boost: float = 0.0

        # Cached scaled sprite & feathered rig layers
        self._layer_key: tuple[int, int, float, int] | None = None
        self._scaled_sprite: QPixmap | None = None
        self._head_pix: QPixmap | None = None
        self._head_uv = QRectF()
        self._ear_l_pix: QPixmap | None = None
        self._ear_l_uv = QRectF()
        self._ear_r_pix: QPixmap | None = None
        self._ear_r_uv = QRectF()
        self._upper_muzzle_pix: QPixmap | None = None
        self._upper_muzzle_uv = QRectF()
        self._jaw_pix: QPixmap | None = None
        self._jaw_uv = QRectF()
        self._cheek_l_pix: QPixmap | None = None
        self._cheek_l_uv = QRectF()
        self._cheek_r_pix: QPixmap | None = None
        self._cheek_r_uv = QRectF()
        self._brow_l_pix: QPixmap | None = None
        self._brow_l_uv = QRectF()
        self._brow_r_pix: QPixmap | None = None
        self._brow_r_uv = QRectF()
        self._leg_l_pix: QPixmap | None = None
        self._leg_l_uv = QRectF()
        self._leg_r_pix: QPixmap | None = None
        self._leg_r_uv = QRectF()
        self._tail_pix: QPixmap | None = None
        self._tail_uv = QRectF()
        self._torso_static_pix: QPixmap | None = None

    def set_viseme(
        self,
        open_y: float,
        spread_x: float,
        teeth: float,
        pressed: float,
        energy: float,
        viseme_name: str = "",
        tongue: float = 0.0,
        muzzle_flare: float = 0.0,
    ) -> None:
        self.mouth_target = max(0.0, min(1.0, float(open_y)))
        self.spread_target = max(-1.0, min(1.0, float(spread_x)))
        self.teeth_target = max(0.0, min(1.0, float(teeth)))
        self.pressed_target = max(0.0, min(1.0, float(pressed)))
        self.speech_energy_target = max(0.0, min(1.0, float(energy)))
        self.tongue_target = max(0.0, min(1.0, float(tongue)))
        self.muzzle_flare_target = max(-0.6, min(0.8, float(muzzle_flare)))
        if viseme_name:
            self.viseme_name = viseme_name
        elif self.pressed_target > 0.4:
            self.viseme_name = "MBP"
        elif self.mouth_target < 0.05:
            self.viseme_name = "REST"
        elif self.spread_target < -0.25:
            self.viseme_name = "OO"
        elif self.spread_target > 0.30:
            self.viseme_name = "EE"
        else:
            self.viseme_name = "AA"
        self.last_viseme_at = time.monotonic()

    def set_named_viseme(self, name: str) -> None:
        oy, sx, th, pr, tg, mf, en = VISEME_SHAPES.get(name, VISEME_SHAPES["REST"])
        self.set_viseme(oy, sx, th, pr, en, viseme_name=name, tongue=tg, muzzle_flare=mf)

    def reset_mouth(self) -> None:
        self.mouth_target = 0.0
        self.spread_target = 0.0
        self.teeth_target = 0.0
        self.pressed_target = 0.0
        self.tongue_target = 0.0
        self.muzzle_flare_target = 0.0
        self.speech_energy_target = 0.0
        self.viseme_name = "REST"

    def trigger_behavior(self, name: str, duration: float | None = None) -> None:
        """Start an autonomous idle movement sequence immediately (also used by tests)."""
        now = time.monotonic()
        self.behavior = name
        self._behavior_started_at = now
        if duration is not None:
            self._behavior_duration = max(0.5, float(duration))
        elif name == "walk_circle":
            self._behavior_duration = self._rng.uniform(4.8, 6.5)
        elif name in ("walk_left", "walk_right", "walk_forward_back", "half_turn"):
            self._behavior_duration = self._rng.uniform(4.2, 6.0)
        elif name in ("look_around", "stretch", "ear_alert"):
            self._behavior_duration = self._rng.uniform(2.6, 4.2)
        else:
            self._behavior_duration = self._rng.uniform(15.0, 42.0)
        self._next_behavior_at = now + self._behavior_duration
        if name != "resting":
            self._last_behavior = name
        self._walk_dir_x = -1.0 if name == "walk_left" else 1.0

    def _pick_next_behavior(self) -> str:
        """Weighted, non-repeating random idle behavior selection (resting most of the time)."""
        pool = [
            ("look_around", 22),
            ("ear_alert", 18),
            ("stretch", 14),
            ("walk_left", 13),
            ("walk_right", 13),
            ("walk_forward_back", 10),
            ("half_turn", 6),
            ("walk_circle", 4),
        ]
        filtered = [(b, w) for b, w in pool if b != self._last_behavior]
        names = [b for b, _ in filtered]
        weights = [w for _, w in filtered]
        return self._rng.choices(names, weights=weights, k=1)[0]

    def _step_autonomous_behavior(self, now: float, dt: float, state: str, emotion: str) -> None:
        """Advance autonomous walking, circular pathing, stretching & looking around."""
        tgt_x = 0.0
        tgt_y = 0.0
        tgt_scale = 1.0
        tgt_yaw = 0.0
        tgt_stretch = 0.0
        self._auto_look_dx = 0.0
        self._auto_look_tilt = 0.0
        self._auto_ear_boost = 0.0

        if state != "Idle":
            # Active interaction overrides autonomous wandering cleanly without interrupting lip-sync
            if self.behavior != "resting":
                self.behavior = "resting"
                self._next_behavior_at = now + self._rng.uniform(15.0, 38.0)
            if state == "Listening":
                tgt_yaw = 0.0
                self._auto_ear_boost = -1.6
            elif state == "Thinking":
                self._auto_look_dx = math.sin(self.phase * 0.7) * 1.1
                self._auto_look_tilt = math.sin(self.phase * 0.5) * 1.4
            elif state == "Speaking":
                if emotion in ("angry", "annoyed"):
                    tgt_yaw = 0.35 * math.sin(min(1.0, (now % 4.0) / 1.5) * math.pi)
                elif emotion == "excited":
                    tgt_y = -0.008 * abs(math.sin(self.phase * 1.8))
                    tgt_scale = 1.015
        else:
            if now >= self._next_behavior_at:
                if self.behavior == "resting":
                    self.trigger_behavior(self._pick_next_behavior())
                else:
                    self.trigger_behavior("resting")

            el = max(0.0, now - self._behavior_started_at)
            dur = max(0.5, self._behavior_duration)
            u = min(1.0, el / dur)

            if self.behavior == "look_around":
                # Smooth left -> right -> center glance
                if u < 0.35:
                    k = math.sin((u / 0.35) * (math.pi * 0.5))
                    self._auto_look_dx = -1.8 * k
                    self._auto_look_tilt = -2.0 * k
                    tgt_yaw = -0.22 * k
                elif u < 0.75:
                    k = math.sin(((u - 0.35) / 0.40) * math.pi)
                    self._auto_look_dx = 1.8 * k
                    self._auto_look_tilt = 2.0 * k
                    tgt_yaw = 0.22 * k
            elif self.behavior == "ear_alert":
                k = math.sin(u * math.pi)
                self._auto_ear_boost = -2.8 * k
                self._auto_look_tilt = 2.2 * k
            elif self.behavior == "stretch":
                k = math.sin(u * math.pi)
                tgt_stretch = k
                tgt_y = -0.014 * k
                self._auto_look_tilt = -1.6 * k
            elif self.behavior in ("walk_left", "walk_right"):
                d = -1.0 if self.behavior == "walk_left" else 1.0
                # 0..0.35 walk out, 0.35..0.65 pause & look around, 0.65..1.0 walk back
                if u < 0.35:
                    k = u / 0.35
                    tgt_x = d * 0.082 * (0.5 - 0.5 * math.cos(k * math.pi))
                    tgt_yaw = d * 0.55
                elif u < 0.65:
                    tgt_x = d * 0.082
                    look_k = math.sin(((u - 0.35) / 0.30) * math.pi * 2.0)
                    self._auto_look_dx = 1.4 * look_k
                    self._auto_look_tilt = 1.8 * look_k
                    tgt_yaw = d * 0.25
                else:
                    k = (u - 0.65) / 0.35
                    tgt_x = d * 0.082 * (0.5 + 0.5 * math.cos(k * math.pi))
                    tgt_yaw = -d * 0.55
            elif self.behavior == "walk_forward_back":
                # Step slightly closer, pause, step back
                if u < 0.35:
                    k = 0.5 - 0.5 * math.cos((u / 0.35) * math.pi)
                    tgt_y = 0.022 * k
                    tgt_scale = 1.0 + 0.042 * k
                elif u < 0.65:
                    tgt_y = 0.022
                    tgt_scale = 1.042
                    self._auto_ear_boost = -1.5
                else:
                    k = 0.5 + 0.5 * math.cos(((u - 0.65) / 0.35) * math.pi)
                    tgt_y = 0.022 * k
                    tgt_scale = 1.0 + 0.042 * k
            elif self.behavior == "half_turn":
                k = math.sin(u * math.pi)
                tgt_yaw = 0.72 * k
                self._auto_look_tilt = 1.5 * k
            elif self.behavior == "walk_circle":
                # Smooth elliptical path returning cleanly to origin (0, 0)
                ang = u * math.tau
                tgt_x = 0.070 * math.sin(ang)
                tgt_y = 0.024 * (1.0 - math.cos(ang))
                tgt_scale = 1.0 + 0.026 * (1.0 - math.cos(ang))
                # Face tangent direction along the ellipse
                tgt_yaw = 0.68 * math.cos(ang)

        # Clamp strictly inside stage bounds & interpolate smoothly (zero teleportation/jitter)
        tgt_x = max(-0.095, min(0.095, tgt_x))
        tgt_y = max(-0.028, min(0.028, tgt_y))
        lerp = min(1.0, dt * 6.5)
        self.walk_x += (tgt_x - self.walk_x) * lerp
        self.walk_y += (tgt_y - self.walk_y) * lerp
        self.walk_scale += (tgt_scale - self.walk_scale) * lerp
        self.turn_yaw += (tgt_yaw - self.turn_yaw) * min(1.0, dt * 7.5)
        self.stretch_amt += (tgt_stretch - self.stretch_amt) * min(1.0, dt * 6.0)

        # Compute actual velocity to drive leg stepping only while physically moving
        vel = math.hypot(self.walk_x - self._prev_walk_x, (self.walk_y - self._prev_walk_y) * 1.6) / max(0.005, dt)
        self._prev_walk_x = self.walk_x
        self._prev_walk_y = self.walk_y
        target_blend = min(1.0, vel * 14.0) if vel > 0.006 else 0.0
        self.walk_blend += (target_blend - self.walk_blend) * min(1.0, dt * 10.0)
        if self.walk_blend > 0.03:
            self.walk_phase = (self.walk_phase + dt * 9.5) % math.tau
        self.tail_sway = math.sin(self.phase * 0.85 + self.walk_phase * 0.5) * (0.4 + 1.4 * self.walk_blend)

    def step(self, state: str, emotion: str, phase: float, audio_level: float = 0.0) -> None:
        """Advance rig interpolation cleanly at 30–60 FPS."""
        now = time.monotonic()
        dt = max(0.005, min(0.08, now - self._step_tick_prev))
        self._step_tick_prev = now
        self.state = state
        self.emotion = emotion
        self.phase = phase
        self._step_autonomous_behavior(now, dt, state, emotion)

        # Blink cycle
        if self.blink_started_at <= 0.0 and now >= self.next_blink_at:
            self.blink_started_at = now
        if self.blink_started_at > 0.0:
            elapsed = now - self.blink_started_at
            dur = 0.14
            if elapsed >= dur:
                self.blink = 0.0
                self.blink_started_at = 0.0
                self.next_blink_at = now + random.uniform(3.0, 5.8)
            else:
                self.blink = math.sin((elapsed / dur) * math.pi)
        else:
            self.blink = 0.0

        # Mouth / Muzzle Viseme Interpolation
        if state == "Speaking":
            since_v = now - self.last_viseme_at
            if emotion == "laughing" and since_v > 0.18:
                # Dedicated laugh burst jaw cadence when no SAPI viseme arrived in last 180ms
                burst = abs(math.sin(now * 13.5))
                mt, st, tt, pt, tg, mf, et = (
                    0.34 + 0.58 * burst,
                    0.52,
                    0.72,
                    0.0,
                    0.0,
                    0.38 * burst,
                    0.75 + 0.25 * burst,
                )
            elif since_v <= 0.22:
                mt, st, tt, pt, tg, mf, et = (
                    self.mouth_target,
                    self.spread_target,
                    self.teeth_target,
                    self.pressed_target,
                    self.tongue_target,
                    self.muzzle_flare_target,
                    self.speech_energy_target,
                )
            elif since_v <= 0.45:
                mt, st, tt, pt, tg, mf, et = 0.04, 0.0, 0.0, 0.0, 0.0, 0.0, 0.16
            else:
                mt = st = tt = pt = tg = mf = 0.0
                et = 0.05

            self.mouth_open += (mt - self.mouth_open) * 0.72
            self.spread_x += (st - self.spread_x) * 0.66
            self.teeth += (tt - self.teeth) * 0.68
            self.pressed += (pt - self.pressed) * 0.74
            self.tongue += (tg - self.tongue) * 0.68
            self.muzzle_flare += (mf - self.muzzle_flare) * 0.65
            self.speech_energy += (et - self.speech_energy) * 0.58
        else:
            self.mouth_open *= 0.48
            self.spread_x *= 0.48
            self.teeth *= 0.48
            self.pressed *= 0.48
            self.tongue *= 0.48
            self.muzzle_flare *= 0.48
            self.speech_energy *= 0.48
            if self.mouth_open < 0.01:
                self.mouth_open = 0.0
            if abs(self.spread_x) < 0.01:
                self.spread_x = 0.0

        # Idle eye micro-glances
        if now >= self.next_glance_at:
            if state == "Idle":
                self.glance_target = (random.uniform(-1.3, 1.3), random.uniform(-0.8, 0.6))
            elif state == "Speaking":
                self.glance_target = (random.uniform(-0.9, 0.9), random.uniform(-0.5, 0.4))
            else:
                self.glance_target = (0.0, 0.0)
            self.next_glance_at = now + random.uniform(2.5, 5.2)

        # Occasional ear perk / twitch when Idle or Listening
        if now >= self.next_ear_at:
            self.ear_twitch_until = now + 0.35
            self.next_ear_at = now + random.uniform(3.5, 7.2)

        active_emo = emotion if state == "Speaking" else ("angry" if state == "Error" else "neutral")
        tgt_squint = 0.0
        tgt_ear_l = 0.0
        tgt_ear_r = 0.0
        tgt_tilt = 0.0
        tgt_nod = 0.0

        if state == "Thinking":
            tgt_bl, tgt_br, tgt_gx, tgt_gy = -2.1, 0.7, -1.5, -0.9
            tgt_tilt = -1.6
            tgt_ear_l, tgt_ear_r = -1.4, 0.5
        elif self.emotion == "sarcastic" and self.state == "Speaking":
            tgt_bl, tgt_br = -2.8, 0.9
            tgt_gx, tgt_gy = self.glance_target
            tgt_squint = 0.22
            tgt_tilt = 1.8
            tgt_ear_l, tgt_ear_r = -1.5, 0.4
        elif active_emo in ("angry", "annoyed"):
            tgt_bl, tgt_br = 2.3, 2.3
            tgt_gx, tgt_gy = (0.0, 0.2)
            tgt_squint = 0.34
            tgt_tilt = -1.2
            tgt_ear_l, tgt_ear_r = 1.8, 1.8
        elif active_emo == "laughing":
            tgt_bl, tgt_br = -2.4, -2.4
            tgt_gx, tgt_gy = self.glance_target
            tgt_squint = 0.48
            tgt_tilt = 1.2 * math.sin(now * 8.0)
            tgt_nod = 0.0
            tgt_ear_l, tgt_ear_r = -1.6, -1.6
        elif active_emo in ("excited", "surprised"):
            tgt_bl, tgt_br = -2.4, -2.4
            tgt_gx, tgt_gy = self.glance_target
            tgt_tilt = 0.9 * math.sin(phase * 1.4)
            tgt_ear_l, tgt_ear_r = -1.8, -1.8
        elif active_emo == "confused":
            tgt_bl, tgt_br = -2.2, 0.6
            tgt_gx, tgt_gy = -1.2, -0.6
            tgt_tilt = 2.6
            tgt_ear_l, tgt_ear_r = -1.5, 0.8
        elif active_emo == "sigh":
            tgt_bl, tgt_br = 1.3, 1.3
            tgt_gx, tgt_gy = (0.0, 0.7)
            tgt_squint = 0.25
            tgt_nod = 0.0
            tgt_ear_l, tgt_ear_r = 1.2, 1.2
        elif state == "Speaking":
            tgt_bl = -1.2 * max(self.speech_energy, 0.35)
            tgt_br = -0.8 * max(self.speech_energy, 0.35)
            tgt_gx, tgt_gy = self.glance_target
            tgt_tilt = 0.8 * math.sin(phase * 0.9)
            tgt_nod = 0.0
            tgt_ear_l = -0.6 * self.speech_energy
            tgt_ear_r = -0.6 * self.speech_energy
        elif state == "Listening":
            tgt_bl, tgt_br, tgt_gx, tgt_gy = -1.0, -1.0, 0.0, 0.0
            tgt_tilt = 0.9
            tgt_ear_l, tgt_ear_r = -1.8 - audio_level * 1.5, -1.8 - audio_level * 1.5
        else:
            tgt_bl, tgt_br = 0.0, 0.0
            tgt_gx, tgt_gy = self.glance_target
            tgt_tilt = 0.6 * math.sin(phase * 0.32)
            if now < self.ear_twitch_until:
                tgt_ear_l = -2.4 * math.sin(((self.ear_twitch_until - now) / 0.35) * math.pi)
                tgt_ear_r = tgt_ear_l * 0.4

        self.brow_l_dy += (tgt_bl - self.brow_l_dy) * 0.26
        self.brow_r_dy += (tgt_br - self.brow_r_dy) * 0.26
        self.gaze_dx += ((tgt_gx + self._auto_look_dx) - self.gaze_dx) * 0.18
        self.gaze_dy += (tgt_gy - self.gaze_dy) * 0.18
        self.squint += (tgt_squint - self.squint) * 0.24
        self.head_tilt_deg += ((tgt_tilt + self._auto_look_tilt + self.turn_yaw * 3.2) - self.head_tilt_deg) * 0.16
        self.head_nod_y += (tgt_nod - self.head_nod_y) * 0.22
        self.ear_l_dy += ((tgt_ear_l + self._auto_ear_boost) - self.ear_l_dy) * 0.24
        self.ear_r_dy += ((tgt_ear_r + self._auto_ear_boost) - self.ear_r_dy) * 0.24

        # Breathing, subtle weight shift & walking vertical bob
        breath_amp = 1.8 if state == "Idle" else (2.4 if active_emo == "laughing" else 1.1)
        walk_bob = -abs(math.sin(self.walk_phase)) * 2.8 * self.walk_blend
        self.breath_y = math.sin(phase * 0.48) * breath_amp + walk_bob
        self.body_sway_x = math.sin(phase * 0.24) * (1.6 if state == "Speaking" else 0.9)

    def ensure_layers(self, avatar_pixmap: QPixmap, sw: int, sh: int, dpr: float) -> QPixmap | None:
        """Build or return cached scaled character & feathered rig patches."""
        if avatar_pixmap.isNull():
            return None
        key = (sw, sh, round(dpr, 2), avatar_pixmap.cacheKey())
        if self._layer_key == key and self._scaled_sprite is not None:
            return self._scaled_sprite

        scaled = avatar_pixmap.scaled(sw, sh, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        self._scaled_sprite = scaled
        self._layer_key = key

        # Extract layered 2D rig patches (Head, Ears, Upper Muzzle/Nose/Whiskers, Lower Jaw, Cheeks, Brows)
        self._head_pix, self._head_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.22, 0.04, 0.56, 0.37, solid_r=0.72
        )
        self._ear_l_pix, self._ear_l_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.24, 0.05, 0.14, 0.14, solid_r=0.52
        )
        self._ear_r_pix, self._ear_r_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.56, 0.05, 0.14, 0.14, solid_r=0.52
        )
        self._upper_muzzle_pix, self._upper_muzzle_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.365, 0.275, 0.210, 0.062, solid_r=0.55
        )
        self._jaw_pix, self._jaw_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.422, 0.344, 0.100, 0.026, solid_r=0.38
        )
        self._cheek_l_pix, self._cheek_l_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.372, 0.302, 0.056, 0.036, solid_r=0.45
        )
        self._cheek_r_pix, self._cheek_r_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.518, 0.302, 0.056, 0.036, solid_r=0.45
        )
        self._brow_l_pix, self._brow_l_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.355, 0.222, 0.068, 0.026, solid_r=0.50
        )
        self._brow_r_pix, self._brow_r_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.520, 0.220, 0.068, 0.026, solid_r=0.50
        )
        # Extract Left Leg, Right Leg, and Tail for real stepping & walking cycles
        self._leg_l_pix, self._leg_l_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.13, 0.72, 0.31, 0.26, solid_r=0.65
        )
        self._leg_r_pix, self._leg_r_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.56, 0.72, 0.31, 0.26, solid_r=0.65
        )
        self._tail_pix, self._tail_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.67, 0.67, 0.32, 0.21, solid_r=0.58
        )
        return scaled

    def paint_character(self, p: QPainter, sr: QRectF, avatar_pixmap: QPixmap, dpr: float) -> None:
        """Render the full layered 2D Rocket rig (body breathing + head tilt + ears + muzzle + lip-sync)."""
        sw = max(16, int(round(sr.width() * dpr)))
        sh = max(16, int(round(sr.height() * dpr)))
        scaled = self.ensure_layers(avatar_pixmap, sw, sh, dpr)
        if scaled is None:
            return

        w = sr.width() * self.walk_scale * (1.0 - 0.10 * abs(self.turn_yaw))
        h = sr.height() * self.walk_scale * (1.0 + 0.025 * self.stretch_amt)
        sx0 = sr.x() + (sr.width() - w) * 0.5 + self.walk_x * sr.width() + self.body_sway_x
        sy0 = sr.y() + (sr.height() - h) + self.walk_y * sr.height() + self.breath_y

        def _uv_rect(uv: QRectF, dx: float = 0.0, dy: float = 0.0, dw: float = 0.0, dh: float = 0.0) -> QRectF:
            return QRectF(
                sx0 + uv.x() * w + dx - dw * 0.5,
                sy0 + uv.y() * h + dy - dh * 0.5,
                uv.width() * w + dw,
                uv.height() * h + dh,
            )

        # 0. Subtle Tail Sway Behind Torso
        if self._tail_pix is not None and abs(self.tail_sway) > 0.15:
            p.drawPixmap(
                _uv_rect(self._tail_uv, self.tail_sway * 1.6, -abs(self.tail_sway) * 0.8),
                self._tail_pix,
                QRectF(self._tail_pix.rect()),
            )

        # 1. Base Full-Body / Torso + Shoulders (breathing + weight shift + walking)
        body_rect = QRectF(sx0, sy0, w, h)
        p.drawPixmap(body_rect, scaled, QRectF(scaled.rect()))

        # 1b. Articulated Alternating Leg / Foot Stepping while walking
        if self.walk_blend > 0.04:
            l_lift = max(0.0, math.sin(self.walk_phase)) * 6.5 * self.walk_blend
            l_swing = math.cos(self.walk_phase) * 5.0 * self.walk_blend
            r_lift = max(0.0, math.sin(self.walk_phase + math.pi)) * 6.5 * self.walk_blend
            r_swing = math.cos(self.walk_phase + math.pi) * 5.0 * self.walk_blend
            if self._leg_l_pix is not None:
                p.drawPixmap(_uv_rect(self._leg_l_uv, l_swing, -l_lift), self._leg_l_pix, QRectF(self._leg_l_pix.rect()))
            if self._leg_r_pix is not None:
                p.drawPixmap(_uv_rect(self._leg_r_uv, r_swing, -r_lift), self._leg_r_pix, QRectF(self._leg_r_pix.rect()))

        # 2. Animated Head Pivot Transform (tilt + ears + entire face/muzzle/mouth locked together)
        p.save()
        neck_pivot = QPointF(sx0 + w * 0.48, sy0 + h * 0.39)
        p.translate(neck_pivot.x(), neck_pivot.y())
        p.rotate(self.head_tilt_deg)
        p.translate(-neck_pivot.x(), -neck_pivot.y())

        # Head patch over base neck seam so tilt looks seamless
        if self._head_pix is not None and abs(self.head_tilt_deg) > 0.15:
            p.drawPixmap(_uv_rect(self._head_uv), self._head_pix, QRectF(self._head_pix.rect()))

        # Ear twitch/perk
        if self._ear_l_pix is not None and abs(self.ear_l_dy) > 0.15:
            p.drawPixmap(_uv_rect(self._ear_l_uv, 0.0, self.ear_l_dy), self._ear_l_pix, QRectF(self._ear_l_pix.rect()))
        if self._ear_r_pix is not None and abs(self.ear_r_dy) > 0.15:
            p.drawPixmap(_uv_rect(self._ear_r_uv, 0.0, self.ear_r_dy), self._ear_r_pix, QRectF(self._ear_r_pix.rect()))

        # Eyebrows
        for brow_pix, brow_uv, dy in (
            (self._brow_l_pix, self._brow_l_uv, self.brow_l_dy),
            (self._brow_r_pix, self._brow_r_uv, self.brow_r_dy),
        ):
            if brow_pix is not None and abs(dy) > 0.12:
                p.drawPixmap(_uv_rect(brow_uv, 0.0, dy), brow_pix, QRectF(brow_pix.rect()))

        # Cheeks (subtle horizontal flare on EE / AA / laughing — never shifts vertically over eyes/nose)
        cheek_dx = self.spread_x * 1.8
        cheek_dy = -max(0.0, self.spread_x) * 0.8
        if abs(cheek_dx) > 0.15 or abs(cheek_dy) > 0.15:
            if self._cheek_l_pix is not None:
                p.drawPixmap(_uv_rect(self._cheek_l_uv, -cheek_dx, cheek_dy), self._cheek_l_pix, QRectF(self._cheek_l_pix.rect()))
            if self._cheek_r_pix is not None:
                p.drawPixmap(_uv_rect(self._cheek_r_uv, cheek_dx, cheek_dy), self._cheek_r_pix, QRectF(self._cheek_r_pix.rect()))

        # Eyes: Blink + Laugh/Angry Squint + Gaze Glints
        eye_centers = (
            (sx0 + self._FB_EYE_L[0] * w, sy0 + self._FB_EYE_L[1] * h),
            (sx0 + self._FB_EYE_R[0] * w, sy0 + self._FB_EYE_R[1] * h),
        )
        eye_rx = w * 0.028
        eye_ry = w * 0.018
        lid_amt = max(self.blink, self.squint * 0.65)
        if lid_amt > 0.04:
            p.setPen(Qt.NoPen)
            lid_col = QColor(6, 14, 28, int(235 * min(1.0, lid_amt * 1.15)))
            for ex, ey in eye_centers:
                lid_h = eye_ry * 1.95 * lid_amt
                p.setBrush(lid_col)
                p.drawEllipse(QPointF(ex, ey - eye_ry * 0.22), eye_rx * 1.15, max(1.5, lid_h))
                p.setPen(QPen(QColor(0, 195, 245, int(150 * lid_amt)), 1.1))
                p.drawArc(QRectF(ex - eye_rx, ey - eye_ry * 0.4, eye_rx * 2.0, max(2.0, lid_h * 1.15)), 180 * 16, 180 * 16)
                p.setPen(Qt.NoPen)

        if self.blink < 0.45:
            glint_alpha = 185 if self.state in ("Listening", "Speaking", "Thinking") else 105
            p.setPen(Qt.NoPen)
            for ex, ey in eye_centers:
                gx = ex + self.gaze_dx
                gy = ey + self.gaze_dy
                p.setBrush(QColor(0, 228, 255, int(glint_alpha * 0.65)))
                p.drawEllipse(QPointF(gx, gy), w * 0.009, w * 0.009)
                p.setBrush(QColor(225, 254, 255, glint_alpha))
                p.drawEllipse(QPointF(gx - w * 0.003, gy - w * 0.003), w * 0.0035, w * 0.0035)

        # Articulated Mouth (AA / EE / OO / FF / MBP / TH / L / REST) + Lower Jaw
        mx = sx0 + self._FB_MOUTH[0] * w
        my = sy0 + self._FB_MOUTH[1] * h
        open_y = self.mouth_open
        spread = self.spread_x
        teeth = self.teeth
        pressed = self.pressed
        tongue = self.tongue

        if pressed > 0.20 and open_y < 0.14:
            # MBP completely closed pressed lips
            p.setPen(QPen(QColor(4, 18, 42, int(215 * pressed)), 2.4, Qt.SolidLine, Qt.RoundCap))
            hw = w * (0.036 * (1.0 + 0.08 * spread))
            p.drawLine(QPointF(mx - hw, my + 0.8), QPointF(mx + hw, my + 0.8))
        elif open_y > 0.02:
            # Top of mouth stays FIXED at my (0.344*h); opening expands strictly DOWNWARD
            jaw_drop = open_y * h * 0.022
            round_f = max(0.0, -spread)
            wide_f = max(0.0, spread)
            cav_rx = w * max(0.016, 0.034 * (1.0 + 0.36 * wide_f - 0.34 * round_f))
            cav_ry = max(1.4, jaw_drop * 0.50)
            cav_cy = my + cav_ry * 0.90

            # Oral cavity anchored below upper lip crease my
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(2, 12, 34, 248))
            p.drawEllipse(QPointF(mx, cav_cy), cav_rx, cav_ry)

            # Upper teeth pinned right beneath upper lip my
            if teeth > 0.20 and open_y > 0.09:
                tooth_w = cav_rx * 1.24
                tooth_h = max(1.2, min(cav_ry * 0.60, h * 0.0055 * teeth))
                p.setBrush(QColor(195, 250, 255, int(222 * min(1.0, teeth))))
                p.drawRoundedRect(QRectF(mx - tooth_w * 0.5, my + 0.8, tooth_w, tooth_h), 1.6, 1.6)

            # Tongue visibility (TH, L, or wide AA) inside lower cavity
            if (tongue > 0.25 or open_y > 0.34) and cav_ry > 2.0:
                tg_y = my + cav_ry * (0.75 if tongue > 0.3 else 1.22)
                tg_rx = cav_rx * (0.60 if tongue > 0.3 else 0.52)
                tg_ry = cav_ry * (0.42 if tongue > 0.3 else 0.36)
                p.setBrush(QColor(0, 182, 248, int(135 * max(open_y, tongue))))
                p.drawEllipse(QPointF(mx, tg_y), tg_rx, tg_ry)

            # Softly blended holographic lip contour
            p.setPen(QPen(QColor(0, 175, 235, 68), 0.9))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(mx, cav_cy), cav_rx, cav_ry)
            p.setPen(Qt.NoPen)

            # Lower Jaw + Chin Fur drops strictly DOWNWARD from v=0.344
            if self._jaw_pix is not None:
                p.drawPixmap(
                    _uv_rect(self._jaw_uv, 0.0, jaw_drop),
                    self._jaw_pix,
                    QRectF(self._jaw_pix.rect()),
                )
        elif self.emotion == "sarcastic" and self.state == "Speaking":
            p.setPen(QPen(QColor(0, 215, 255, 135), 1.6, Qt.SolidLine, Qt.RoundCap))
            hw = w * 0.032
            p.drawLine(QPointF(mx - hw * 0.6, my + 0.6), QPointF(mx + hw, my - 1.4))

        p.restore()
