"""Centralized 2D Rocket Raccoon Character Animation Controller, Contoured Eyelids, Rigged Walking & Viseme Lip-Sync."""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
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

# Formal movement state machine states
MOVEMENT_STATES = (
    "IDLE",
    "LOOK_AROUND",
    "WALK_LEFT",
    "WALK_RIGHT",
    "CIRCULAR_WALK",
    "TURN",
    "RETURN_TO_POSITION",
    "REST",
)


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


def _smoothstep(t: float) -> float:
    x = max(0.0, min(1.0, t))
    return x * x * (3.0 - 2.0 * x)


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


def _split_upper_and_legs(scaled: QPixmap, sw: int, sh: int, dpr: float) -> tuple[QPixmap, QPixmap, QPixmap, QRectF, QRectF]:
    """Cleanly separate upper torso/head from left & right legs so walking NEVER creates double ghost legs."""
    split_y = int(0.755 * sh)
    mid_x = int(0.50 * sw)
    feather_h = max(6, int(0.025 * sh))

    # 1. Upper body (0 .. split_y + feather) with soft bottom fade into legs
    upper = QPixmap(scaled.size())
    upper.setDevicePixelRatio(dpr)
    upper.fill(Qt.transparent)
    up = QPainter(upper)
    up.drawPixmap(0, 0, scaled)
    up.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    um = QLinearGradient(0, split_y - feather_h, 0, split_y + feather_h)
    um.setColorAt(0.0, QColor(0, 0, 0, 255))
    um.setColorAt(1.0, QColor(0, 0, 0, 0))
    up.fillRect(0, 0, sw, split_y - feather_h, QColor(0, 0, 0, 255))
    up.fillRect(0, split_y - feather_h, sw, feather_h * 2, um)
    up.fillRect(0, split_y + feather_h, sw, sh - (split_y + feather_h), QColor(0, 0, 0, 0))
    up.end()

    # 2. Left leg crop (0.10..0.50, 0.72..1.00) & Right leg crop (0.50..0.90, 0.72..1.00)
    leg_v0 = 0.725
    leg_vh = 1.0 - leg_v0
    ly0 = int(leg_v0 * sh)
    lh = sh - ly0

    def _crop_leg(x0: int, lw: int) -> QPixmap:
        c = scaled.copy(x0, ly0, lw, lh)
        c.setDevicePixelRatio(dpr)
        out = QPixmap(c.size())
        out.setDevicePixelRatio(dpr)
        out.fill(Qt.transparent)
        lp = QPainter(out)
        lp.drawPixmap(0, 0, c)
        lp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        lm = QLinearGradient(0, 0, 0, feather_h * 2)
        lm.setColorAt(0.0, QColor(0, 0, 0, 0))
        lm.setColorAt(1.0, QColor(0, 0, 0, 255))
        lp.fillRect(0, 0, lw, feather_h * 2, lm)
        lp.fillRect(0, feather_h * 2, lw, lh - feather_h * 2, QColor(0, 0, 0, 255))
        lp.end()
        return out

    lx0 = int(0.08 * sw)
    lw_l = mid_x - lx0
    rx0 = mid_x
    lw_r = int(0.92 * sw) - rx0
    leg_l = _crop_leg(lx0, max(8, lw_l))
    leg_r = _crop_leg(rx0, max(8, lw_r))
    leg_l_uv = QRectF(lx0 / sw, leg_v0, lw_l / sw, leg_vh)
    leg_r_uv = QRectF(rx0 / sw, leg_v0, lw_r / sw, leg_vh)
    return upper, leg_l, leg_r, leg_l_uv, leg_r_uv


class RocketCharacterRig:
    """Single centralized Rocket Raccoon character animation controller (priority system, contoured blinks, walking & lip-sync)."""

    # Exact normalized landmark coordinates on 1176x1510 rocket_hologram_hd.png / rocket_fullbody_hd.png
    _FB_EYE_L = (0.386, 0.265)
    _FB_EYE_R = (0.562, 0.262)
    _FB_MOUTH = (0.472, 0.344)

    def __init__(self) -> None:
        now = time.monotonic()
        self._rng = random.Random()
        self.state = "Idle"
        self.emotion = "neutral"
        self.viseme_name = "REST"
        self.phase = 0.0
        self._anim_time = 0.0
        self._step_tick_prev = now

        # Priority 1: Speaking & Viseme Lip-Sync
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

        # Natural Contoured Blinking Controller (variable duration, slow/quick, slight asymmetry)
        self.next_blink_at = now + self._rng.uniform(2.8, 5.6)
        self.blink_started_at = 0.0
        self._blink_duration = 0.18
        self._blink_asym_delay = 0.0
        self._blink_double_pending = False
        self.blink = 0.0
        self.blink_l = 0.0
        self.blink_r = 0.0
        self.squint = 0.0

        # Subtle Eye Gaze & Expression Channels
        self.brow_l_dy = 0.0
        self.brow_r_dy = 0.0
        self.gaze_dx = 0.0
        self.gaze_dy = 0.0
        self.next_glance_at = now + self._rng.uniform(3.0, 6.2)
        self.glance_target = (0.0, 0.0)

        # Single Root Character Transform (zero conflicting transforms!)
        self.head_tilt_deg = 0.0
        self.head_nod_y = 0.0
        self.breath_y = 0.0
        self.body_sway_x = 0.0
        self.ear_l_dy = 0.0
        self.ear_r_dy = 0.0

        # Priority 4 & 5: Formal Movement State Machine
        # States: IDLE, LOOK_AROUND, WALK_LEFT, WALK_RIGHT, CIRCULAR_WALK, TURN, RETURN_TO_POSITION, REST
        self.behavior: str = "REST"
        self._behavior_started_at: float = now
        self._behavior_duration: float = self._rng.uniform(20.0, 52.0)
        self._next_behavior_at: float = now + self._behavior_duration
        self._last_behavior: str = "REST"

        self.walk_x: float = 0.0
        self.walk_y: float = 0.0
        self.walk_scale: float = 1.0
        self.turn_yaw: float = 0.0
        self.walk_phase: float = 0.0
        self.walk_blend: float = 0.0
        self.stretch_amt: float = 0.0
        self._prev_walk_x: float = 0.0
        self._prev_walk_y: float = 0.0
        self._auto_look_dx: float = 0.0
        self._auto_look_tilt: float = 0.0
        self._return_start_x: float = 0.0
        self._return_start_y: float = 0.0
        self._return_start_scale: float = 1.0

        # Cached scaled sprite & clean non-overlapping rig layers
        self._layer_key: tuple[int, int, float, int] | None = None
        self._scaled_sprite: QPixmap | None = None
        self._upper_body_pix: QPixmap | None = None
        self._leg_l_pix: QPixmap | None = None
        self._leg_l_uv = QRectF()
        self._leg_r_pix: QPixmap | None = None
        self._leg_r_uv = QRectF()
        self._jaw_pix: QPixmap | None = None
        self._jaw_uv = QRectF()

    # --- Public Controls ---------------------------------------------------------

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

    def trigger_blink(self, kind: str = "normal") -> None:
        """Trigger a smooth natural blink ('quick', 'normal', 'slow', or 'double')."""
        now = time.monotonic()
        self.blink_started_at = now
        self._blink_double_pending = (kind == "double")
        if kind == "quick":
            self._blink_duration = self._rng.uniform(0.12, 0.15)
            self._blink_asym_delay = 0.0
        elif kind == "slow":
            self._blink_duration = self._rng.uniform(0.30, 0.38)
            self._blink_asym_delay = self._rng.uniform(0.012, 0.025)
        else:
            self._blink_duration = self._rng.uniform(0.17, 0.22)
            self._blink_asym_delay = self._rng.uniform(0.0, 0.015)

    def trigger_behavior(self, name: str, duration: float | None = None) -> None:
        """Transition the movement state machine cleanly to a single active movement state."""
        alias_map = {
            "resting": "REST",
            "idle": "IDLE",
            "look_around": "LOOK_AROUND",
            "walk_left": "WALK_LEFT",
            "walk_right": "WALK_RIGHT",
            "walk_circle": "CIRCULAR_WALK",
            "circular_walk": "CIRCULAR_WALK",
            "half_turn": "TURN",
            "turn": "TURN",
            "stretch": "IDLE",
            "return": "RETURN_TO_POSITION",
            "return_to_position": "RETURN_TO_POSITION",
        }
        canonical = alias_map.get(name.strip().lower(), name.strip().upper())
        if canonical not in MOVEMENT_STATES:
            canonical = "REST"

        now = time.monotonic()
        self.behavior = canonical
        self._behavior_started_at = now
        if canonical == "RETURN_TO_POSITION":
            self._return_start_x = self.walk_x
            self._return_start_y = self.walk_y
            self._return_start_scale = self.walk_scale
            self._behavior_duration = duration if duration is not None else 1.15
        elif duration is not None:
            self._behavior_duration = max(0.5, float(duration))
        elif canonical == "CIRCULAR_WALK":
            self._behavior_duration = self._rng.uniform(5.2, 6.8)
        elif canonical in ("WALK_LEFT", "WALK_RIGHT", "TURN"):
            self._behavior_duration = self._rng.uniform(4.4, 6.0)
        elif canonical in ("LOOK_AROUND", "IDLE"):
            self._behavior_duration = self._rng.uniform(2.8, 4.4)
        else:  # REST
            self._behavior_duration = self._rng.uniform(20.0, 60.0)

        self._next_behavior_at = now + self._behavior_duration
        if canonical not in ("REST", "RETURN_TO_POSITION"):
            self._last_behavior = canonical

    def _pick_next_behavior(self) -> str:
        """Weighted, non-repeating random autonomous movement selection."""
        pool = [
            ("LOOK_AROUND", 28),
            ("IDLE", 20),          # subtle stretch / posture shift
            ("WALK_LEFT", 16),
            ("WALK_RIGHT", 16),
            ("TURN", 12),
            ("CIRCULAR_WALK", 8),
        ]
        filtered = [(b, w) for b, w in pool if b != self._last_behavior]
        names = [b for b, _ in filtered]
        weights = [w for _, w in filtered]
        return self._rng.choices(names, weights=weights, k=1)[0]

    # --- Centralized Priority Update Loop ----------------------------------------

    def _step_blink(self, now: float) -> None:
        if self.blink_started_at <= 0.0 and now >= self.next_blink_at:
            r = self._rng.random()
            kind = "slow" if r < 0.16 else ("quick" if r < 0.42 else ("double" if r < 0.52 else "normal"))
            self.trigger_blink(kind)

        if self.blink_started_at > 0.0:
            dur = max(0.10, self._blink_duration)
            el_l = now - self.blink_started_at
            el_r = max(0.0, el_l - self._blink_asym_delay)

            def _lid_curve(el: float) -> float:
                if el <= 0.0 or el >= dur:
                    return 0.0
                # Natural mammal blink: closes slightly faster (42%) than it reopens (58%)
                u = el / dur
                if u < 0.42:
                    return _smoothstep(u / 0.42)
                return _smoothstep(1.0 - (u - 0.42) / 0.58)

            self.blink_l = _lid_curve(el_l)
            self.blink_r = _lid_curve(el_r)
            self.blink = max(self.blink_l, self.blink_r)

            if el_l >= dur + self._blink_asym_delay:
                self.blink = self.blink_l = self.blink_r = 0.0
                self.blink_started_at = 0.0
                if self._blink_double_pending:
                    self._blink_double_pending = False
                    self.next_blink_at = now + self._rng.uniform(0.14, 0.22)
                else:
                    self.next_blink_at = now + self._rng.uniform(3.0, 6.4)
        else:
            self.blink = self.blink_l = self.blink_r = 0.0

    def _step_movement_state_machine(self, now: float, dt: float, state: str, emotion: str) -> None:
        """Priority-aware single-state movement controller with smooth acceleration & return."""
        tgt_x = 0.0
        tgt_y = 0.0
        tgt_scale = 1.0
        tgt_yaw = 0.0
        tgt_stretch = 0.0
        self._auto_look_dx = 0.0
        self._auto_look_tilt = 0.0

        # Priorities 1 & 2 (Speaking / Listening) smoothly override wandering via RETURN_TO_POSITION
        if state != "Idle":
            if self.behavior not in ("REST", "RETURN_TO_POSITION"):
                if abs(self.walk_x) > 0.008 or abs(self.walk_y) > 0.005:
                    self.trigger_behavior("RETURN_TO_POSITION", duration=0.85)
                else:
                    self.trigger_behavior("REST")

            if self.behavior == "RETURN_TO_POSITION":
                u = _smoothstep((now - self._behavior_started_at) / max(0.25, self._behavior_duration))
                tgt_x = self._return_start_x * (1.0 - u)
                tgt_y = self._return_start_y * (1.0 - u)
                tgt_scale = self._return_start_scale + (1.0 - self._return_start_scale) * u
                if u >= 1.0:
                    self.trigger_behavior("REST")
            elif state == "Thinking":
                self._auto_look_dx = math.sin(self._anim_time * 1.1) * 1.0
                self._auto_look_tilt = math.sin(self._anim_time * 0.8) * 1.1
            elif state == "Speaking" and emotion in ("angry", "annoyed"):
                tgt_yaw = 0.22 * math.sin(min(1.0, (now % 4.5) / 1.8) * math.pi)
            elif state == "Speaking" and emotion == "excited":
                tgt_scale = 1.012
        else:
            # Priority 4 & 5: Idle & Autonomous Movement State Machine
            if now >= self._next_behavior_at:
                if self.behavior == "REST":
                    self.trigger_behavior(self._pick_next_behavior())
                elif self.behavior != "RETURN_TO_POSITION" and (abs(self.walk_x) > 0.008 or abs(self.walk_y) > 0.005):
                    self.trigger_behavior("RETURN_TO_POSITION", duration=1.1)
                else:
                    self.trigger_behavior("REST")

            el = max(0.0, now - self._behavior_started_at)
            dur = max(0.4, self._behavior_duration)
            u = min(1.0, el / dur)

            if self.behavior == "LOOK_AROUND":
                if u < 0.35:
                    k = _smoothstep(u / 0.35)
                    self._auto_look_dx = -1.6 * k
                    self._auto_look_tilt = -1.5 * k
                    tgt_yaw = -0.18 * k
                elif u < 0.72:
                    k = math.sin(((u - 0.35) / 0.37) * math.pi)
                    self._auto_look_dx = 1.6 * k
                    self._auto_look_tilt = 1.5 * k
                    tgt_yaw = 0.18 * k
            elif self.behavior == "IDLE":
                # Gentle stretch / posture weight shift
                k = math.sin(u * math.pi)
                tgt_stretch = k
                self._auto_look_tilt = -1.2 * k
            elif self.behavior in ("WALK_LEFT", "WALK_RIGHT"):
                d = -1.0 if self.behavior == "WALK_LEFT" else 1.0
                if u < 0.36:
                    k = _smoothstep(u / 0.36)
                    tgt_x = d * 0.075 * k
                    tgt_yaw = d * 0.42 * math.sin(k * math.pi)
                elif u < 0.64:
                    tgt_x = d * 0.075
                    lk = math.sin(((u - 0.36) / 0.28) * math.tau)
                    self._auto_look_dx = 1.3 * lk
                    self._auto_look_tilt = 1.3 * lk
                else:
                    k = _smoothstep(1.0 - (u - 0.64) / 0.36)
                    tgt_x = d * 0.075 * k
                    tgt_yaw = -d * 0.42 * math.sin(k * math.pi)
            elif self.behavior == "TURN":
                k = math.sin(u * math.pi)
                tgt_yaw = 0.55 * k
                self._auto_look_tilt = 1.2 * k
            elif self.behavior == "CIRCULAR_WALK":
                ang = _smoothstep(u) * math.tau
                tgt_x = 0.064 * math.sin(ang)
                tgt_y = 0.020 * (1.0 - math.cos(ang))
                tgt_scale = 1.0 + 0.020 * (1.0 - math.cos(ang))
                tgt_yaw = 0.48 * math.cos(ang) * math.sin(u * math.pi)
            elif self.behavior == "RETURN_TO_POSITION":
                k = _smoothstep(u)
                tgt_x = self._return_start_x * (1.0 - k)
                tgt_y = self._return_start_y * (1.0 - k)
                tgt_scale = self._return_start_scale + (1.0 - self._return_start_scale) * k

        tgt_x = max(-0.090, min(0.090, tgt_x))
        tgt_y = max(-0.025, min(0.025, tgt_y))
        lerp = min(1.0, dt * 6.0)
        self.walk_x += (tgt_x - self.walk_x) * lerp
        self.walk_y += (tgt_y - self.walk_y) * lerp
        self.walk_scale += (tgt_scale - self.walk_scale) * lerp
        self.turn_yaw += (tgt_yaw - self.turn_yaw) * min(1.0, dt * 6.5)
        self.stretch_amt += (tgt_stretch - self.stretch_amt) * min(1.0, dt * 5.5)

        vel = math.hypot(self.walk_x - self._prev_walk_x, (self.walk_y - self._prev_walk_y) * 1.6) / max(0.005, dt)
        self._prev_walk_x = self.walk_x
        self._prev_walk_y = self.walk_y
        target_blend = min(1.0, vel * 15.0) if vel > 0.005 else 0.0
        self.walk_blend += (target_blend - self.walk_blend) * min(1.0, dt * 9.0)
        if self.walk_blend > 0.02:
            self.walk_phase = (self.walk_phase + dt * 8.8) % math.tau

    def step(self, state: str, emotion: str, phase: float, audio_level: float = 0.0) -> None:
        """Advance all animations from a single monotonic clock with zero jitter."""
        now = time.monotonic()
        dt = max(0.005, min(0.06, now - self._step_tick_prev))
        self._step_tick_prev = now
        self._anim_time += dt
        self.state = state
        self.emotion = emotion
        self.phase = phase

        self._step_blink(now)
        self._step_movement_state_machine(now, dt, state, emotion)

        # Priority 1: Speaking & Viseme Lip-Sync
        if state == "Speaking":
            since_v = now - self.last_viseme_at
            if emotion == "laughing" and since_v > 0.18:
                burst = abs(math.sin(self._anim_time * 13.0))
                mt, st, tt, pt, tg, mf, et = (
                    0.34 + 0.56 * burst,
                    0.50,
                    0.72,
                    0.0,
                    0.0,
                    0.35 * burst,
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
                mt, st, tt, pt, tg, mf, et = 0.04, 0.0, 0.0, 0.0, 0.0, 0.0, 0.14
            else:
                mt = st = tt = pt = tg = mf = 0.0
                et = 0.05

            self.mouth_open += (mt - self.mouth_open) * 0.70
            self.spread_x += (st - self.spread_x) * 0.64
            self.teeth += (tt - self.teeth) * 0.66
            self.pressed += (pt - self.pressed) * 0.72
            self.tongue += (tg - self.tongue) * 0.66
            self.muzzle_flare += (mf - self.muzzle_flare) * 0.62
            self.speech_energy += (et - self.speech_energy) * 0.55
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

        # Subtle Idle Eye Glances
        if now >= self.next_glance_at:
            if state == "Idle" and self.behavior == "REST":
                self.glance_target = (self._rng.uniform(-1.1, 1.1), self._rng.uniform(-0.6, 0.5))
            elif state == "Speaking":
                self.glance_target = (self._rng.uniform(-0.7, 0.7), self._rng.uniform(-0.4, 0.3))
            else:
                self.glance_target = (0.0, 0.0)
            self.next_glance_at = now + self._rng.uniform(3.0, 6.2)

        # Priority 3: Facial Expressions (single active emotion, never stacked randomly)
        active_emo = emotion if state == "Speaking" else ("angry" if state == "Error" else "neutral")
        tgt_squint = 0.0
        tgt_tilt = 0.0
        if state == "Thinking":
            tgt_gx, tgt_gy = -1.2, -0.7
            tgt_tilt = -1.2
        elif active_emo == "sarcastic":
            tgt_gx, tgt_gy = self.glance_target
            tgt_squint = 0.24
            tgt_tilt = 1.4
        elif active_emo in ("angry", "annoyed"):
            tgt_gx, tgt_gy = (0.0, 0.2)
            tgt_squint = 0.36
            tgt_tilt = -1.0
        elif active_emo == "laughing":
            tgt_gx, tgt_gy = self.glance_target
            tgt_squint = 0.48
            tgt_tilt = 1.0 * math.sin(self._anim_time * 8.0)
        elif active_emo == "confused":
            tgt_gx, tgt_gy = -1.0, -0.5
            tgt_tilt = 2.2
        elif active_emo == "sigh":
            tgt_gx, tgt_gy = (0.0, 0.5)
            tgt_squint = 0.22
        elif state == "Speaking":
            tgt_gx, tgt_gy = self.glance_target
            tgt_tilt = 0.6 * math.sin(self._anim_time * 1.4)
        elif state == "Listening":
            tgt_gx, tgt_gy = (0.0, 0.0)
            tgt_tilt = 0.5
        else:
            tgt_gx, tgt_gy = self.glance_target
            tgt_tilt = 0.35 * math.sin(self._anim_time * 0.55)

        self.gaze_dx += ((tgt_gx + self._auto_look_dx) - self.gaze_dx) * min(1.0, dt * 8.0)
        self.gaze_dy += (tgt_gy - self.gaze_dy) * min(1.0, dt * 8.0)
        self.squint += (tgt_squint - self.squint) * min(1.0, dt * 10.0)
        self.head_tilt_deg += ((tgt_tilt + self._auto_look_tilt + self.turn_yaw * 2.2) - self.head_tilt_deg) * min(1.0, dt * 7.5)
        self.head_nod_y = 0.0

        # Smooth monotonic breathing + walking vertical bob (zero abrupt phase jumps!)
        breath_amp = 1.3 if state == "Idle" else (2.0 if active_emo == "laughing" else 0.9)
        walk_bob = -abs(math.sin(self.walk_phase)) * 2.6 * self.walk_blend
        self.breath_y = math.sin(self._anim_time * 1.45) * breath_amp + walk_bob
        self.body_sway_x = math.sin(self._anim_time * 0.65) * (0.9 if state == "Speaking" else 0.5)

    # --- Layer Caching & Single-Root Rendering -----------------------------------

    def ensure_layers(self, avatar_pixmap: QPixmap, sw: int, sh: int, dpr: float) -> QPixmap | None:
        if avatar_pixmap.isNull():
            return None
        key = (sw, sh, round(dpr, 2), avatar_pixmap.cacheKey())
        if self._layer_key == key and self._scaled_sprite is not None:
            return self._scaled_sprite

        scaled = avatar_pixmap.scaled(sw, sh, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        self._scaled_sprite = scaled
        self._layer_key = key

        # Clean non-overlapping torso + separate left/right legs (ZERO double ghost legs!)
        self._upper_body_pix, self._leg_l_pix, self._leg_r_pix, self._leg_l_uv, self._leg_r_uv = _split_upper_and_legs(
            scaled, sw, sh, dpr
        )
        # Feathered lower jaw patch pinned strictly below the mouth crease (v=0.344)
        self._jaw_pix, self._jaw_uv = _extract_feathered_patch(
            scaled, sw, sh, dpr, 0.422, 0.344, 0.100, 0.026, solid_r=0.38
        )
        return scaled

    @staticmethod
    def _paint_contoured_eyelid(
        p: QPainter,
        ex: float,
        ey: float,
        rx: float,
        ry: float,
        close_amt: float,
        tilt_deg: float,
    ) -> None:
        """Render a natural raccoon-style contoured upper + subtle lower eyelid closing smoothly over the eye."""
        if close_amt <= 0.02:
            return
        p.save()
        p.translate(ex, ey)
        p.rotate(tilt_deg)

        # Clip to exact almond eye contour so eyelid NEVER bleeds as a box/oval over fur
        eye_clip = QPainterPath()
        eye_clip.moveTo(-rx * 1.08, 0.0)
        eye_clip.cubicTo(-rx * 0.55, -ry * 1.18, rx * 0.55, -ry * 1.18, rx * 1.08, 0.0)
        eye_clip.cubicTo(rx * 0.55, ry * 1.05, -rx * 0.55, ry * 1.05, -rx * 1.08, 0.0)
        eye_clip.closeSubpath()
        p.setClipPath(eye_clip)

        # Upper eyelid descends from top contour (-ry*1.2) down to (+ry*0.95)
        upper_y = -ry * 1.2 + (ry * 2.15) * close_amt
        lid_grad = QLinearGradient(0, -ry * 1.2, 0, upper_y)
        lid_grad.setColorAt(0.0, QColor(9, 34, 68, 245))
        lid_grad.setColorAt(0.75, QColor(4, 18, 40, 248))
        lid_grad.setColorAt(1.0, QColor(2, 10, 26, 252))
        p.setPen(Qt.NoPen)
        p.setBrush(lid_grad)
        p.drawRect(QRectF(-rx * 1.2, -ry * 1.3, rx * 2.4, upper_y - (-ry * 1.3)))

        # Subtle lower eyelid rises ~18% to meet upper lid naturally
        lower_y = ry * 1.10 - (ry * 0.42) * close_amt
        p.setBrush(QColor(5, 22, 46, int(220 * close_amt)))
        p.drawRect(QRectF(-rx * 1.2, lower_y, rx * 2.4, ry * 1.3 - lower_y))

        # Soft cyan holographic lash rim along the descending eyelid edge
        p.setPen(QPen(QColor(0, 205, 255, int(155 * close_amt)), 1.05))
        p.drawLine(QPointF(-rx * 1.05, upper_y), QPointF(rx * 1.05, upper_y))
        p.restore()

    def paint_character(self, p: QPainter, sr: QRectF, avatar_pixmap: QPixmap, dpr: float) -> None:
        """Render Rocket using ONE root character transform with zero ghosting or detached parts."""
        sw = max(16, int(round(sr.width() * dpr)))
        sh = max(16, int(round(sr.height() * dpr)))
        scaled = self.ensure_layers(avatar_pixmap, sw, sh, dpr)
        if scaled is None:
            return

        w = sr.width() * self.walk_scale * (1.0 - 0.08 * abs(self.turn_yaw))
        h = sr.height() * self.walk_scale * (1.0 + 0.022 * self.stretch_amt)
        sx0 = sr.x() + (sr.width() - w) * 0.5 + self.walk_x * sr.width() + self.body_sway_x
        sy0 = sr.y() + (sr.height() - h) + self.walk_y * sr.height() + self.breath_y

        def _uv_rect(uv: QRectF, dx: float = 0.0, dy: float = 0.0) -> QRectF:
            return QRectF(
                sx0 + uv.x() * w + dx,
                sy0 + uv.y() * h + dy,
                uv.width() * w,
                uv.height() * h,
            )

        # Single Root Transform (gentle whole-character lean/tilt around foot center — ZERO detached head/ears!)
        p.save()
        root_pivot = QPointF(sx0 + w * 0.50, sy0 + h * 0.92)
        p.translate(root_pivot)
        p.rotate(self.head_tilt_deg * 0.45)
        p.translate(-root_pivot.x(), -root_pivot.y())

        if self.walk_blend > 0.02 and self._upper_body_pix is not None and self._leg_l_pix is not None and self._leg_r_pix is not None:
            # Clean non-overlapping Left & Right Leg stepping UNDER upper torso
            l_lift = max(0.0, math.sin(self.walk_phase)) * 6.0 * self.walk_blend
            l_swing = math.cos(self.walk_phase) * 4.5 * self.walk_blend
            r_lift = max(0.0, math.sin(self.walk_phase + math.pi)) * 6.0 * self.walk_blend
            r_swing = math.cos(self.walk_phase + math.pi) * 4.5 * self.walk_blend
            p.drawPixmap(_uv_rect(self._leg_l_uv, l_swing, -l_lift), self._leg_l_pix, QRectF(self._leg_l_pix.rect()))
            p.drawPixmap(_uv_rect(self._leg_r_uv, r_swing, -r_lift), self._leg_r_pix, QRectF(self._leg_r_pix.rect()))
            p.drawPixmap(QRectF(sx0, sy0, w, h), self._upper_body_pix, QRectF(self._upper_body_pix.rect()))
        else:
            p.drawPixmap(QRectF(sx0, sy0, w, h), scaled, QRectF(scaled.rect()))

        # Natural Contoured Eyes: Eye Glint (fades smoothly under lids) + Contoured Eyelids
        eye_l = (sx0 + self._FB_EYE_L[0] * w, sy0 + self._FB_EYE_L[1] * h)
        eye_r = (sx0 + self._FB_EYE_R[0] * w, sy0 + self._FB_EYE_R[1] * h)
        eye_rx = w * 0.030
        eye_ry = w * 0.020
        lid_l = min(1.0, max(self.blink_l, self.squint * 0.58))
        lid_r = min(1.0, max(self.blink_r, self.squint * 0.58))

        base_glint = 175 if self.state in ("Listening", "Speaking", "Thinking") else 95
        p.setPen(Qt.NoPen)
        for (ex, ey), lid_c in ((eye_l, lid_l), (eye_r, lid_r)):
            vis = max(0.0, 1.0 - lid_c * 1.15)
            if vis > 0.04:
                gx = ex + self.gaze_dx
                gy = ey + self.gaze_dy
                ga = int(base_glint * vis)
                p.setBrush(QColor(0, 228, 255, int(ga * 0.60)))
                p.drawEllipse(QPointF(gx, gy), w * 0.0085, w * 0.0085)
                p.setBrush(QColor(225, 254, 255, ga))
                p.drawEllipse(QPointF(gx - w * 0.0028, gy - w * 0.0028), w * 0.0032, w * 0.0032)

        self._paint_contoured_eyelid(p, eye_l[0], eye_l[1], eye_rx, eye_ry, lid_l, tilt_deg=8.0)
        self._paint_contoured_eyelid(p, eye_r[0], eye_r[1], eye_rx, eye_ry, lid_r, tilt_deg=-8.0)

        # Articulated Mouth pinned strictly to muzzle crease (0.472, 0.344) — opens DOWNWARD ONLY
        mx = sx0 + self._FB_MOUTH[0] * w
        my = sy0 + self._FB_MOUTH[1] * h
        open_y = self.mouth_open
        spread = self.spread_x
        teeth = self.teeth
        pressed = self.pressed
        tongue = self.tongue

        if pressed > 0.20 and open_y < 0.14:
            p.setPen(QPen(QColor(4, 18, 42, int(215 * pressed)), 2.2, Qt.SolidLine, Qt.RoundCap))
            hw = w * (0.035 * (1.0 + 0.08 * spread))
            p.drawLine(QPointF(mx - hw, my + 0.6), QPointF(mx + hw, my + 0.6))
        elif open_y > 0.02:
            jaw_drop = open_y * h * 0.022
            round_f = max(0.0, -spread)
            wide_f = max(0.0, spread)
            cav_rx = w * max(0.016, 0.034 * (1.0 + 0.36 * wide_f - 0.34 * round_f))
            cav_ry = max(1.4, jaw_drop * 0.50)
            cav_cy = my + cav_ry * 0.90

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(2, 12, 34, 248))
            p.drawEllipse(QPointF(mx, cav_cy), cav_rx, cav_ry)

            if teeth > 0.20 and open_y > 0.09:
                tooth_w = cav_rx * 1.24
                tooth_h = max(1.2, min(cav_ry * 0.60, h * 0.0055 * teeth))
                p.setBrush(QColor(195, 250, 255, int(222 * min(1.0, teeth))))
                p.drawRoundedRect(QRectF(mx - tooth_w * 0.5, my + 0.8, tooth_w, tooth_h), 1.6, 1.6)

            if (tongue > 0.25 or open_y > 0.34) and cav_ry > 2.0:
                tg_y = my + cav_ry * (0.75 if tongue > 0.3 else 1.22)
                tg_rx = cav_rx * (0.60 if tongue > 0.3 else 0.52)
                tg_ry = cav_ry * (0.42 if tongue > 0.3 else 0.36)
                p.setBrush(QColor(0, 182, 248, int(135 * max(open_y, tongue))))
                p.drawEllipse(QPointF(mx, tg_y), tg_rx, tg_ry)

            p.setPen(QPen(QColor(0, 175, 235, 68), 0.9))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(mx, cav_cy), cav_rx, cav_ry)
            p.setPen(Qt.NoPen)

            if self._jaw_pix is not None:
                p.drawPixmap(_uv_rect(self._jaw_uv, 0.0, jaw_drop), self._jaw_pix, QRectF(self._jaw_pix.rect()))
        elif self.emotion == "sarcastic" and self.state == "Speaking":
            p.setPen(QPen(QColor(0, 215, 255, 130), 1.5, Qt.SolidLine, Qt.RoundCap))
            hw = w * 0.031
            p.drawLine(QPointF(mx - hw * 0.6, my + 0.6), QPointF(mx + hw, my - 1.2))

        p.restore()
