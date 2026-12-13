"""ROCKET AI — Optional Second Interface: Rocket Holographic Desktop (Minimal Cyber-Glass Desktop & Orbital Hologram)."""

from __future__ import annotations

from datetime import datetime
import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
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


def make_desktop_app_icon(kind: str, size: int = 38) -> QIcon:
    """Render 3x supersampled Windows desktop & taskbar icons cleanly without external files."""
    scale = 3.0
    pix = QPixmap(int(size * scale), int(size * scale))
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.scale(scale, scale)

    s = float(size)
    cx, cy = s * 0.5, s * 0.5

    if kind == "windows_start":
        # Windows-11 cyan 4-pane glow logo
        gap = 2.0
        pane = (s * 0.56 - gap) * 0.5
        x0 = cx - s * 0.28
        y0 = cy - s * 0.28
        colors = ["#3CE8FF", "#16BFFF", "#0A96FF", "#0073E6"]
        p.setPen(Qt.NoPen)
        idx = 0
        for r in range(2):
            for c in range(2):
                p.setBrush(QColor(colors[idx]))
                p.drawRoundedRect(QRectF(x0 + c * (pane + gap), y0 + r * (pane + gap), pane, pane), 1.6, 1.6)
                idx += 1

    elif kind == "this_pc":
        # Crisp metallic monitor + stand
        mg = QLinearGradient(4, 5, s - 4, s * 0.72)
        mg.setColorAt(0.0, QColor("#29C7FF"))
        mg.setColorAt(1.0, QColor("#065FB8"))
        p.setPen(QPen(QColor("#A5EEFF"), 1.3))
        p.setBrush(mg)
        p.drawRoundedRect(QRectF(5, 6, s - 10, s * 0.56), 2.5, 2.5)
        p.setBrush(QColor("#0B2038"))
        p.drawRect(QRectF(cx - 2.5, s * 0.62, 5.0, 5.0))
        p.setPen(QPen(QColor("#92DEFF"), 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx - 7.0, s * 0.77), QPointF(cx + 7.0, s * 0.77))

    elif kind == "recycle_bin":
        # Translucent cyan frosted glass bin
        p.setPen(QPen(QColor("#B7E8FF"), 1.3))
        p.setBrush(QColor(135, 215, 255, 165))
        poly = QPolygonF([
            QPointF(cx - 9, 9), QPointF(cx + 9, 9),
            QPointF(cx + 7, s - 6), QPointF(cx - 7, s - 6),
        ])
        p.drawPolygon(poly)
        p.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx - 10.5, 8.5), QPointF(cx + 10.5, 8.5))
        for dx in (-3.2, 0.0, 3.2):
            p.setPen(QPen(QColor(235, 252, 255, 190), 1.1))
            p.drawLine(QPointF(cx + dx, 13), QPointF(cx + dx * 0.85, s - 9))

    elif kind == "explorer":
        # Windows 11 golden folder
        p.setPen(QPen(QColor("#D99018"), 1.0))
        p.setBrush(QColor("#F3B429"))
        p.drawRoundedRect(QRectF(4, 8, s * 0.45, 7), 2.0, 2.0)
        fg = QLinearGradient(4, 11, s - 4, s - 6)
        fg.setColorAt(0.0, QColor("#FFE16B"))
        fg.setColorAt(1.0, QColor("#E29A1B"))
        p.setBrush(fg)
        p.drawRoundedRect(QRectF(4, 11, s - 8, s - 17), 3.0, 3.0)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#0F6CBD"))
        p.drawRect(QRectF(cx - 7, s - 10, 14, 3.5))

    elif kind == "chrome":
        r = s * 0.38
        # Classic red/yellow/green wheel + blue iris
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#EA4335"))
        p.drawPie(QRectF(cx - r, cy - r, r * 2, r * 2), 30 * 16, 135 * 16)
        p.setBrush(QColor("#FBBC05"))
        p.drawPie(QRectF(cx - r, cy - r, r * 2, r * 2), -90 * 16, 120 * 16)
        p.setBrush(QColor("#34A853"))
        p.drawPie(QRectF(cx - r, cy - r, r * 2, r * 2), 165 * 16, 105 * 16)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(cx, cy), r * 0.47, r * 0.47)
        p.setBrush(QColor("#4285F4"))
        p.drawEllipse(QPointF(cx, cy), r * 0.36, r * 0.36)

    elif kind == "edge":
        r = s * 0.38
        eg = QLinearGradient(cx - r, cy - r, cx + r, cy + r)
        eg.setColorAt(0.0, QColor("#36E0A8"))
        eg.setColorAt(0.55, QColor("#0E9CEE"))
        eg.setColorAt(1.0, QColor("#0B509E"))
        p.setPen(Qt.NoPen)
        p.setBrush(eg)
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setBrush(QColor("#01050D"))
        p.drawEllipse(QPointF(cx + r * 0.14, cy + r * 0.10), r * 0.36, r * 0.36)
        p.setBrush(QColor(20, 200, 255, 190))
        p.drawChord(QRectF(cx - r, cy - r, r * 2, r * 2), 25 * 16, 155 * 16)

    elif kind == "steam":
        r = s * 0.38
        sg = QLinearGradient(cx, cy - r, cx, cy + r)
        sg.setColorAt(0.0, QColor("#112142"))
        sg.setColorAt(1.0, QColor("#1A84C6"))
        p.setPen(QPen(QColor(150, 215, 255, 160), 1.0))
        p.setBrush(sg)
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(QColor("#FFFFFF"), 2.4, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx - r * 0.65, cy + r * 0.12), QPointF(cx + r * 0.25, cy - r * 0.22))
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx + r * 0.28, cy - r * 0.22), 4.0, 4.0)
        p.drawEllipse(QPointF(cx - r * 0.14, cy + r * 0.30), 3.0, 3.0)

    elif kind == "discord":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#5865F2"))
        p.drawRoundedRect(QRectF(4, 4, s - 8, s - 8), 8.0, 8.0)
        # Compact controller / visor badge
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(cx - 8.5, cy - 5.5, 17.0, 11.0), 4.5, 4.5)
        p.setBrush(QColor("#5865F2"))
        p.drawEllipse(QPointF(cx - 3.6, cy), 2.1, 2.3)
        p.drawEllipse(QPointF(cx + 3.6, cy), 2.1, 2.3)

    elif kind == "epic":
        p.setPen(QPen(QColor("#E2ECF5"), 1.3))
        p.setBrush(QColor("#1B212A"))
        shield = QPolygonF([
            QPointF(cx - 10, 6), QPointF(cx + 10, 6),
            QPointF(cx + 10, s * 0.68), QPointF(cx, s - 5), QPointF(cx - 10, s * 0.68),
        ])
        p.drawPolygon(shield)
        f = QFont("Segoe UI", 6, QFont.Black)
        p.setFont(f)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(cx - 10, 8, 20, s * 0.56), Qt.AlignCenter, "EPIC")

    elif kind == "vscode":
        p.setPen(QPen(QColor("#38B6FF"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(cx - 8, cy - 5), QPointF(cx + 6, cy + 8))
        p.drawLine(QPointF(cx - 8, cy + 5), QPointF(cx + 6, cy - 8))
        p.setPen(QPen(QColor("#007ACC"), 3.2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx + 7, cy - 9), QPointF(cx + 7, cy + 9))

    elif kind == "search":
        p.setPen(QPen(QColor("#A8E8FF"), 1.8, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx - 2.0, cy - 2.0), 5.5, 5.5)
        p.drawLine(QPointF(cx + 2.2, cy + 2.2), QPointF(cx + 7.2, cy + 7.2))

    elif kind == "wifi":
        p.setPen(QPen(QColor("#CFF4FF"), 1.6, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        for rad in (8.0, 5.2, 2.6):
            p.drawArc(QRectF(cx - rad, cy + 2.0 - rad, rad * 2, rad * 2), 45 * 16, 90 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#CFF4FF"))
        p.drawEllipse(QPointF(cx, cy + 4.5), 1.4, 1.4)

    elif kind == "speaker":
        p.setPen(QPen(QColor("#CFF4FF"), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QColor("#CFF4FF"))
        cone = QPolygonF([
            QPointF(cx - 6, cy - 2.2), QPointF(cx - 2.5, cy - 2.2),
            QPointF(cx + 1.5, cy - 5.2), QPointF(cx + 1.5, cy + 5.2),
            QPointF(cx - 2.5, cy + 2.2), QPointF(cx - 6, cy + 2.2),
        ])
        p.drawPolygon(cone)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(cx + 1.0, cy - 4.2, 5.5, 8.4), -50 * 16, 100 * 16)

    elif kind == "bell":
        p.setPen(QPen(QColor("#D8F6FF"), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(cx - 5.5, cy + 3.5)
        path.quadTo(cx - 5.0, cy - 5.5, cx, cy - 6.0)
        path.quadTo(cx + 5.0, cy - 5.5, cx + 5.5, cy + 3.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(cx - 1.5, cy + 5.5), QPointF(cx + 1.5, cy + 5.5))

    p.end()
    return QIcon(pix)


class _DesktopShortcutButton(QPushButton):
    """Minimal vertical desktop icon button with crisp icon and subtle label."""

    def __init__(self, key: str, icon_kind: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.shortcut_key = key
        self.setFixedSize(78, 72)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"Open {label}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 5, 4, 4)
        lay.setSpacing(3)

        ic = QLabel()
        ic.setFixedSize(36, 36)
        ic.setAlignment(Qt.AlignCenter)
        ic.setPixmap(make_desktop_app_icon(icon_kind, 36).pixmap(36, 36))
        ic.setAttribute(Qt.WA_TransparentForMouseEvents)
        ic.setStyleSheet("background: transparent; border: none;")

        txt = QLabel(label)
        txt.setWordWrap(True)
        txt.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        txt.setAttribute(Qt.WA_TransparentForMouseEvents)
        txt.setStyleSheet(
            "color: #EBF7FF; font-size: 9.5px; font-weight: 500; "
            "background: transparent; border: none;"
        )

        lay.addWidget(ic, 0, Qt.AlignHCenter)
        lay.addWidget(txt, 1)

        self.setStyleSheet(
            """
            QPushButton {
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: rgba(0, 178, 255, 0.14);
                border: 1px solid rgba(0, 217, 255, 0.45);
            }
            QPushButton:pressed {
                background-color: rgba(0, 178, 255, 0.28);
            }
            """
        )


class HolographicDesktopStage(QWidget):
    """Centered glowing cyan holographic Rocket surrounded by black void, orbital rings & cardinal star flares."""

    _FB_EYE_L = (0.384, 0.265)
    _FB_EYE_R = (0.562, 0.262)
    _FB_MOUTH = (0.470, 0.333)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(360, 320)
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

        # Viseme & facial expression state (reuses audio-driven TTS callbacks)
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
        self._light_energy = 0.42

        # Open floating holographic circles & bright energy motes matching reference
        rng = random.Random(77)
        self._bubbles: list[tuple[float, float, float, float, bool]] = []
        for i in range(18):
            ang = rng.uniform(0.0, math.tau)
            dist = rng.uniform(0.32, 0.96)
            r = rng.uniform(3.5, 11.5)
            hollow = (i % 3 != 0)
            self._bubbles.append((math.cos(ang) * dist, math.sin(ang) * dist, r, rng.uniform(0.0, 6.28), hollow))

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._apply_timer_interval()

    def _apply_timer_interval(self) -> None:
        if not self.isVisible():
            return
        if self._quality == "low":
            interval = 50 if self._state == "Speaking" else 80
        elif self._quality == "high":
            interval = 26 if self._state == "Speaking" else 34
        else:
            interval = 34 if self._state == "Speaking" else 46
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
            step = 0.08 if self._state in ("Thinking", "Executing") else (0.05 if self._state == "Listening" else 0.025)
            target_light = 0.68 if self._state == "Listening" else (0.58 if self._state in ("Thinking", "Executing") else 0.42)

        self._light_energy += (target_light - self._light_energy) * 0.20
        self._exec_burst *= 0.85
        self._error_pulse *= 0.90
        self._phase = (self._phase + step) % (math.tau * 8.0)
        if self.isVisible():
            self.update()

    def _draw_star_flare(self, p: QPainter, x: float, y: float, r: float, intensity: float) -> None:
        g = QRadialGradient(QPointF(x, y), r)
        g.setColorAt(0.0, QColor(240, 254, 255, int(235 * intensity)))
        g.setColorAt(0.28, QColor(0, 224, 255, int(165 * intensity)))
        g.setColorAt(1.0, QColor(0, 217, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), r, r)

        # Sharp 4-point star flare spikes
        p.setPen(QPen(QColor(225, 253, 255, int(225 * intensity)), 1.5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(x - r * 1.15, y), QPointF(x + r * 1.15, y))
        p.drawLine(QPointF(x, y - r * 1.15), QPointF(x, y + r * 1.15))

    def _rebuild_ring_cache(self, width: int, height: int, dpr: float) -> None:
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = float(width), float(height)
        cx = w * 0.50
        cy = h * 0.49
        ring_r = min(w * 0.42, h * 0.435, 360.0)

        # 1. Pure deep electric cyan radial glow behind Rocket
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        aura = QRadialGradient(QPointF(cx, cy), ring_r * 1.15)
        aura.setColorAt(0.0, QColor(0, 225, 255, 130))
        aura.setColorAt(0.45, QColor(8, 123, 255, 65))
        aura.setColorAt(0.86, QColor(0, 200, 255, 22))
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(aura)
        p.drawEllipse(QPointF(cx, cy), ring_r * 1.15, ring_r * 1.15)

        # 2. Concentric outer telemetry circle & degree segmented frame (matching reference)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 175, 255, 85), 14.0))
        p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)
        p.setPen(QPen(QColor(165, 250, 255, 225), 2.4))
        p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)

        p.setPen(QPen(QColor(0, 200, 255, 175), 1.5))
        p.drawEllipse(QPointF(cx, cy), ring_r * 0.90, ring_r * 0.90)

        # Glowing segmented telemetry bars & radial data ticks around outer circumference
        p.setPen(QPen(QColor(0, 224, 255, 165), 4.6, Qt.SolidLine, Qt.FlatCap))
        r_seg = ring_r * 1.045
        seg_rect = QRectF(cx - r_seg, cy - r_seg, r_seg * 2, r_seg * 2)
        for sd, sp in [(12, 22), (48, 16), (104, 24), (144, 18), (196, 24), (236, 16), (288, 26), (330, 18)]:
            p.drawArc(seg_rect, sd * 16, sp * 16)

        for deg in range(0, 360, 4):
            rad = math.radians(deg)
            is_maj = deg % 20 == 0
            r0 = ring_r * (0.930 if is_maj else 0.962)
            r1 = ring_r * (1.07 if is_maj else 1.022)
            alpha = 225 if is_maj else 120
            p.setPen(QPen(QColor(135, 248, 255, alpha), 2.5 if is_maj else 1.2))
            p.drawLine(
                QPointF(cx + math.cos(rad) * r0, cy + math.sin(rad) * r0),
                QPointF(cx + math.cos(rad) * r1, cy + math.sin(rad) * r1),
            )

        # 3. Signature Cardinal Star Flares [North, South, East, West]
        for deg in (0, 90, 180, 270):
            rad = math.radians(deg)
            self._draw_star_flare(p, cx + math.cos(rad) * ring_r, cy + math.sin(rad) * ring_r, 34.0, 0.92)
        p.restore()

        # 4. Centered Full-Body Cyan Hologram Rocket Inside Circular HUD Frame
        if not self._avatar_pixmap.isNull():
            target_h = max(210.0, ring_r * 1.68)
            target_w = target_h * (self._avatar_pixmap.width() / max(1.0, float(self._avatar_pixmap.height())))
            sw = max(16, int(round(target_w * dpr)))
            sh = max(16, int(round(target_h * dpr)))
            scaled = self._avatar_pixmap.scaled(sw, sh, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)

            sx0 = cx - target_w * 0.50
            sy0 = cy - target_h * 0.49
            self._sprite_rect = QRectF(sx0, sy0, target_w, target_h)
            p.drawPixmap(self._sprite_rect, scaled, QRectF(scaled.rect()))

        p.end()
        self._ring_cache = pix
        self._ring_cache_key = (width, height, dpr, self._quality)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        w, h = float(self.width()), float(self.height())
        dpr = max(1.0, float(self.devicePixelRatioF()))
        cx, cy = w * 0.50, h * 0.49
        ring_r = min(w * 0.42, h * 0.435, 360.0)

        key = (self.width(), self.height(), dpr, self._quality)
        if self._ring_cache is None or self._ring_cache_key != key:
            self._rebuild_ring_cache(self.width(), self.height(), dpr)

        if self._ring_cache is not None:
            p.drawPixmap(0, 0, self._ring_cache)

        # Tilted interlocking orbital gyroscopic light rings + open holo bubbles + state pulses
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        le = self._light_energy
        pulse = 0.5 + 0.5 * math.sin(self._phase * 1.6)

        if self._state == "Error":
            orb_col = QColor(255, 58, 92, int(190 + 55 * pulse))
        elif self._state == "Speaking":
            orb_col = QColor(145, 250, 255, int(165 + 85 * max(self._speech_energy, self._mouth_open)))
        elif self._state == "Listening":
            orb_col = QColor(45, 238, 255, int(165 + 80 * max(pulse, self._audio_level)))
        else:
            orb_col = QColor(0, 224, 255, int(140 + 40 * pulse))

        orbits = [
            (-18.0, ring_r * 1.06, ring_r * 0.34, 1.0),
            (18.0, ring_r * 1.04, ring_r * 0.32, -1.2),
            (4.0, ring_r * 0.94, ring_r * 0.22, 0.8),
        ]
        if self._quality == "low":
            orbits = orbits[:2]

        for tilt_deg, rx, ry, spd in orbits:
            p.save()
            p.translate(cx, cy + ring_r * 0.14)
            p.rotate(tilt_deg)
            p.setBrush(Qt.NoBrush)
            # Soft neon bloom ellipse
            p.setPen(QPen(QColor(orb_col.red(), orb_col.green(), orb_col.blue(), 68), 6.2))
            p.drawEllipse(QPointF(0, 0), rx, ry)
            # Crisp razor orbital ring
            p.setPen(QPen(QColor(185, 252, 255, int(190 * le + 40)), 1.7))
            p.drawEllipse(QPointF(0, 0), rx, ry)

            # Travelling photon flare around orbit
            t_ang = self._phase * spd
            fx, fy = math.cos(t_ang) * rx, math.sin(t_ang) * ry
            self._draw_star_flare(p, fx, fy, 18.0, 0.72 * le + 0.25)
            p.restore()

        # Rotating holographic arc segments on outer frame
        arc_rot = int(math.degrees(self._phase * (1.5 if self._state in ("Thinking", "Executing") else 0.45))) % 360
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(orb_col, 3.0, Qt.SolidLine, Qt.RoundCap))
        rr = ring_r * 0.955
        rect_o = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
        for sd, sp in [(arc_rot, 54), ((arc_rot + 120) % 360, 48), ((arc_rot + 240) % 360, 52)]:
            p.drawArc(rect_o, sd * 16, sp * 16)

        # Listening shockwave ring / Execution burst / Speaking scan
        if self._state == "Listening":
            prog = (self._phase * 0.28) % 1.0
            wr = ring_r * (0.78 + 0.28 * prog)
            p.setPen(QPen(QColor(0, 232, 255, int((1.0 - prog) * (120 + 115 * max(0.3, self._audio_level)))), 2.4))
            p.drawEllipse(QPointF(cx, cy), wr, wr)
        elif self._state == "Thinking":
            prog = (self._phase * 0.35) % 1.0
            sy = (cy + ring_r * 0.8) - prog * (ring_r * 1.6)
            p.setPen(QPen(QColor(150, 252, 255, int(130 * (1.0 - prog))), 1.8))
            p.drawLine(QPointF(cx - ring_r * 0.72, sy), QPointF(cx + ring_r * 0.72, sy))
        elif self._exec_burst > 0.02:
            wr = ring_r * (0.88 + 0.24 * (1.0 - self._exec_burst))
            p.setPen(QPen(QColor(145, 252, 255, int(self._exec_burst * 220)), 3.0))
            p.drawEllipse(QPointF(cx, cy), wr, wr)

        # Open floating holographic circles & glowing micro dots inside sphere
        b_limit = 8 if self._quality == "low" else (14 if self._quality == "balanced" else len(self._bubbles))
        for bx_f, by_f, br, seed, hollow in self._bubbles[:b_limit]:
            drift = math.sin(self._phase * 0.7 + seed) * 5.0
            bx = cx + bx_f * ring_r * 0.78 + drift
            by = cy + by_f * ring_r * 0.72 + math.cos(self._phase * 0.55 + seed) * 4.0
            tw = 0.45 + 0.55 * math.sin(self._phase * 1.3 + seed)
            if hollow:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(0, 224, 255, int(145 * tw + 45)), 1.25))
                p.drawEllipse(QPointF(bx, by), br, br)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(190, 252, 255, int(185 * tw + 45)))
                p.drawEllipse(QPointF(bx, by), br * 0.38, br * 0.38)
        p.restore()

        # Subtle blinking & audio-reactive viseme mouth sync on hologram face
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


class HolographicDesktopWidget(QWidget):
    """Second optional UI interface matching the Rocket Holographic Desktop reference blueprint."""

    send_requested = Signal(str)
    mic_toggled = Signal()
    stop_speaking_requested = Signal()
    vision_toggled = Signal()
    vision_pause_toggled = Signal()
    vision_stop_requested = Signal()
    vision_quality_changed = Signal(str)
    command_shortcut_requested = Signal(str)
    desktop_shortcut_requested = Signal(str)
    switch_interface_requested = Signal(str)
    roast_requested = Signal()
    minimize_requested = Signal()
    maximize_requested = Signal()
    close_requested = Signal()

    LEFT_ICONS: list[tuple[str, str, str]] = [
        ("this_pc", "this_pc", "This PC"),
        ("recycle_bin", "recycle_bin", "Recycle Bin"),
        ("chrome", "chrome", "Google\nChrome"),
        ("edge", "edge", "Microsoft\nEdge"),
        ("steam", "steam", "Steam"),
        ("discord", "discord", "Discord"),
        ("epic", "epic", "Epic Games\nLauncher"),
        ("vscode", "vscode", "Visual Studio\nCode"),
    ]

    PINNED_TASKBAR_APPS: list[tuple[str, str, str]] = [
        ("explorer", "this_pc", "File Explorer"),
        ("edge", "edge", "Microsoft Edge"),
        ("chrome", "chrome", "Google Chrome"),
        ("discord", "discord", "Discord"),
        ("steam", "steam", "Steam"),
    ]

    def __init__(self, system_ctrl: SystemController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.system_ctrl = system_ctrl
        self._busy = False
        self._speaking = False
        self._listening = False
        self._quality = "balanced"
        self._online = False
        self._roast_active = False

        self._build_ui()

        self._tray_timer = QTimer(self)
        self._tray_timer.timeout.connect(self._refresh_tray)
        self._tray_timer.start(2000)
        self._refresh_tray()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_tray()
        if not self._tray_timer.isActive():
            self._tray_timer.start(2000)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._tray_timer.stop()
        super().hideEvent(event)

    def cleanup(self) -> None:
        self._tray_timer.stop()
        self.orb.cleanup()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Pure obsidian-black desktop stage surface
        desktop_area = QFrame()
        desktop_area.setObjectName("HoloDesktopCanvas")
        desktop_area.setStyleSheet(
            "QFrame#HoloDesktopCanvas { background-color: #000207; border: none; }"
        )
        desk_lay = QHBoxLayout(desktop_area)
        desk_lay.setContentsMargins(14, 12, 14, 6)
        desk_lay.setSpacing(10)

        # 1. Left Minimal Desktop Icon Launcher Column
        left_strip = QVBoxLayout()
        left_strip.setSpacing(4)
        for icon_kind, action_key, label in self.LEFT_ICONS:
            btn = _DesktopShortcutButton(action_key, icon_kind, label)
            btn.clicked.connect(lambda _c=False, k=action_key: self.desktop_shortcut_requested.emit(k))
            left_strip.addWidget(btn)
        left_strip.addStretch(1)
        desk_lay.addLayout(left_strip, 0)

        # 2. Central Hologram Stage + Subtle Frosted Notification Toast / Feed + Top-Right Window Pill
        center_col = QVBoxLayout()
        center_col.setContentsMargins(0, 0, 0, 0)
        center_col.setSpacing(4)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        self.transcript_preview = QLabel("")
        self.transcript_preview.setAlignment(Qt.AlignCenter)
        self.transcript_preview.setStyleSheet(
            "color: #36E8FF; font-style: italic; font-weight: 700; font-size: 12px; background: transparent;"
        )
        self.transcript_preview.setVisible(False)

        self.status_badge = QLabel("● OFFLINE")
        self.status_badge.setStyleSheet(
            "color: #82DCFF; font-size: 10px; font-weight: 700; letter-spacing: 0.8px; "
            "background: rgba(6, 18, 36, 0.72); border: 1px solid rgba(0, 217, 255, 0.30); "
            "border-radius: 10px; padding: 2px 9px;"
        )

        # Minimal top-right frameless window controls matching unobtrusive desktop style
        win_box = QFrame()
        win_box.setFixedSize(92, 24)
        win_box.setStyleSheet(
            "QFrame { background-color: rgba(8, 16, 30, 0.72); "
            "border: 1px solid rgba(0, 217, 255, 0.25); border-radius: 12px; }"
        )
        wb_lay = QHBoxLayout(win_box)
        wb_lay.setContentsMargins(5, 0, 5, 0)
        wb_lay.setSpacing(2)
        for ch, sig, col in [
            ("—", self.minimize_requested, "#9BE8FF"),
            ("□", self.maximize_requested, "#9BE8FF"),
            ("✕", self.close_requested, "#FF6B85"),
        ]:
            b = QPushButton(ch)
            b.setFixedSize(24, 20)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ border: none; background: transparent; color: {col}; font-weight: 800; padding: 0; }}"
                "QPushButton:hover { color: #FFFFFF; }"
            )
            b.clicked.connect(sig.emit)
            wb_lay.addWidget(b)

        top_bar.addWidget(self.status_badge)
        top_bar.addStretch(1)
        top_bar.addWidget(self.transcript_preview)
        top_bar.addStretch(1)
        top_bar.addWidget(win_box)
        center_col.addLayout(top_bar)

        self.center_stack = QStackedWidget()
        self.center_stack.setStyleSheet("background: transparent;")

        holo_page = QWidget()
        holo_page.setStyleSheet("background: transparent;")
        hp_lay = QVBoxLayout(holo_page)
        hp_lay.setContentsMargins(0, 0, 0, 0)
        hp_lay.setSpacing(6)

        self.orb = HolographicDesktopStage()
        hp_lay.addWidget(self.orb, 1)

        # Frosted glass response toast popup (cleanly hidden until Rocket replies or Bell clicked)
        self.response_banner = QFrame()
        self.response_banner.setMaximumWidth(720)
        self.response_banner.setStyleSheet(
            "QFrame { background-color: rgba(6, 16, 34, 0.90); "
            "border: 1px solid rgba(0, 217, 255, 0.55); border-radius: 12px; }"
        )
        rb_lay = QHBoxLayout(self.response_banner)
        rb_lay.setContentsMargins(14, 8, 10, 8)
        rb_lay.setSpacing(10)
        self.current_response_label = QLabel("")
        self.current_response_label.setWordWrap(True)
        self.current_response_label.setMaximumHeight(76)
        self.current_response_label.setStyleSheet(
            "color: #EFF9FF; font-size: 12.5px; border: none; background: transparent;"
        )
        rb_close = QPushButton("×")
        rb_close.setFixedSize(22, 22)
        rb_close.setStyleSheet("border: none; background: transparent; color: #90E6FF; font-weight: 800;")
        rb_close.clicked.connect(lambda: self.response_banner.setVisible(False))
        rb_lay.addWidget(self.current_response_label, 1)
        rb_lay.addWidget(rb_close, 0, Qt.AlignTop)
        self.response_banner.setVisible(False)
        hp_lay.addWidget(self.response_banner, 0, Qt.AlignHCenter)

        self.center_stack.addWidget(holo_page)

        # Page 1: Scrollable conversation history drawer (opened from Bell / Start menu)
        feed_page = QWidget()
        feed_page.setStyleSheet("background: transparent;")
        fp_lay = QVBoxLayout(feed_page)
        fp_lay.setContentsMargins(32, 10, 32, 10)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(
            "QScrollArea { border: 1px solid rgba(0, 217, 255, 0.35); border-radius: 14px; "
            "background: rgba(4, 12, 26, 0.88); }"
        )
        self.feed_container = QWidget()
        self.feed_container.setStyleSheet("background: transparent;")
        self.feed_layout = QVBoxLayout(self.feed_container)
        self.feed_layout.setContentsMargins(12, 12, 12, 12)
        self.feed_layout.setSpacing(8)
        self.feed_layout.addStretch(1)
        self.scroll.setWidget(self.feed_container)
        fp_lay.addWidget(self.scroll, 1)
        self.center_stack.addWidget(feed_page)

        center_col.addWidget(self.center_stack, 1)

        # Compact Vision status bar when Screen Vision is live
        self.vision_live_bar = QFrame()
        self.vision_live_bar.setMaximumWidth(700)
        self.vision_live_bar.setStyleSheet(
            "QFrame { background-color: rgba(4, 15, 32, 0.90); "
            "border: 1px solid rgba(0, 217, 255, 0.55); border-radius: 10px; }"
        )
        vl_lay = QHBoxLayout(self.vision_live_bar)
        vl_lay.setContentsMargins(12, 5, 10, 5)
        vl_lay.setSpacing(8)
        self.vision_badge_lbl = QLabel("● LIVE VISION")
        self.vision_badge_lbl.setStyleSheet("color: #00F5C4; font-size: 11px; font-weight: 800; background: transparent;")
        self.vision_activity_lbl = QLabel("Screen sharing active")
        self.vision_activity_lbl.setStyleSheet("color: #E8F8FF; font-size: 11px; background: transparent;")
        self.vision_pause_btn = QPushButton("Pause")
        self.vision_pause_btn.setFixedHeight(22)
        self.vision_pause_btn.clicked.connect(self.vision_pause_toggled.emit)
        self.vision_stop_btn = QPushButton("Stop Vision")
        self.vision_stop_btn.setFixedHeight(22)
        self.vision_stop_btn.clicked.connect(self.vision_stop_requested.emit)
        vl_lay.addWidget(self.vision_badge_lbl)
        vl_lay.addWidget(self.vision_activity_lbl, 1)
        vl_lay.addWidget(self.vision_pause_btn)
        vl_lay.addWidget(self.vision_stop_btn)
        self.vision_live_bar.setVisible(False)
        center_col.addWidget(self.vision_live_bar, 0, Qt.AlignHCenter)

        desk_lay.addLayout(center_col, 1)
        # Symmetry spacer on right matching left icon strip width
        right_spacer = QWidget()
        right_spacer.setFixedWidth(78)
        right_spacer.setStyleSheet("background: transparent;")
        desk_lay.addWidget(right_spacer, 0)

        root.addWidget(desktop_area, 1)

        # 3. Bottom Windows-11 Style Translucent Glassmorphic Taskbar
        self.taskbar = QFrame()
        self.taskbar.setObjectName("HoloTaskbar")
        self.taskbar.setFixedHeight(50)
        self.taskbar.setStyleSheet(
            """
            QFrame#HoloTaskbar {
                background-color: rgba(7, 15, 29, 0.90);
                border-top: 1px solid rgba(0, 217, 255, 0.30);
            }
            """
        )
        tb = QHBoxLayout(self.taskbar)
        tb.setContentsMargins(14, 4, 14, 4)
        tb.setSpacing(8)

        # Left quick status / Settings / Roast pill
        self.tb_settings_btn = QPushButton()
        self.tb_settings_btn.setFixedSize(34, 34)
        self.tb_settings_btn.setCursor(Qt.PointingHandCursor)
        self.tb_settings_btn.setIcon(make_tactical_icon("settings", "#6EEBFF", 18))
        self.tb_settings_btn.setToolTip("Open Rocket Settings (Appearance -> Interface Style)")
        self.tb_settings_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 6px; }"
            "QPushButton:hover { background: rgba(0, 217, 255, 0.16); }"
        )
        self.tb_settings_btn.clicked.connect(lambda: self.command_shortcut_requested.emit("settings"))

        self.tb_roast_btn = QPushButton("ROAST")
        self.tb_roast_btn.setFixedHeight(26)
        self.tb_roast_btn.setCursor(Qt.PointingHandCursor)
        self._style_roast_btn(False)
        self.tb_roast_btn.clicked.connect(self.roast_requested.emit)

        tb.addWidget(self.tb_settings_btn)
        tb.addWidget(self.tb_roast_btn)
        tb.addStretch(1)

        # Center Taskbar Dock (Start + Search/Ask Rocket Bar + Pinned App Icons)
        self.start_btn = QPushButton()
        self.start_btn.setFixedSize(36, 36)
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.start_btn.setIcon(make_desktop_app_icon("windows_start", 24))
        self.start_btn.setIconSize(QSize(24, 24))
        self.start_btn.setToolTip("Rocket Start Menu & Command Launcher")
        self.start_btn.setStyleSheet(
            "QPushButton { background: transparent; border-radius: 6px; border: none; }"
            "QPushButton:hover { background-color: rgba(0, 217, 255, 0.18); }"
        )
        self.start_btn.clicked.connect(self._open_start_menu)
        tb.addWidget(self.start_btn)

        # Glassmorphic Taskbar Search + Voice/Vision Pill
        search_pill = QFrame()
        search_pill.setFixedHeight(36)
        search_pill.setMinimumWidth(340)
        search_pill.setMaximumWidth(490)
        search_pill.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        search_pill.setStyleSheet(
            """
            QFrame {
                background-color: rgba(24, 42, 68, 0.74);
                border: 1px solid rgba(110, 224, 255, 0.36);
                border-radius: 18px;
            }
            """
        )
        sp_lay = QHBoxLayout(search_pill)
        sp_lay.setContentsMargins(12, 2, 6, 2)
        sp_lay.setSpacing(6)

        search_ic = QLabel()
        search_ic.setFixedSize(16, 16)
        search_ic.setPixmap(make_desktop_app_icon("search", 16).pixmap(16, 16))
        search_ic.setStyleSheet("background: transparent; border: none;")

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Search or ask Rocket")
        self.input_box.setStyleSheet(
            "QLineEdit { background: transparent; border: none; color: #F2FAFF; font-size: 12.5px; }"
        )
        self.input_box.returnPressed.connect(self._on_send_clicked)

        self.mic_btn = _MicOrbButton()
        self.mic_btn.setFixedSize(28, 28)
        self.mic_btn.clicked.connect(self.mic_toggled.emit)

        self.vision_btn = RocketVisionButton()
        self.vision_btn.setFixedSize(28, 28)
        self.vision_btn.clicked.connect(self.vision_toggled.emit)

        self.stop_btn = QPushButton("STOP")
        self.stop_btn.setFixedHeight(24)
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setStyleSheet(
            "QPushButton { background-color: rgba(255, 48, 79, 0.25); color: #FFD6DE; "
            "border: 1px solid #FF304F; border-radius: 12px; font-weight: 800; font-size: 9.5px; padding: 0 8px; }"
        )
        self.stop_btn.clicked.connect(self.stop_speaking_requested.emit)
        self.stop_btn.setVisible(False)

        self.send_btn = QPushButton()
        self.send_btn.setFixedSize(26, 26)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setIcon(make_tactical_icon("send", "#00D9FF", 15))
        self.send_btn.setStyleSheet(
            "QPushButton { background-color: rgba(0, 217, 255, 0.16); border: 1px solid rgba(0, 217, 255, 0.55); border-radius: 13px; }"
            "QPushButton:hover { background-color: rgba(0, 217, 255, 0.35); }"
        )
        self.send_btn.clicked.connect(self._on_send_clicked)

        sp_lay.addWidget(search_ic)
        sp_lay.addWidget(self.input_box, 1)
        sp_lay.addWidget(self.mic_btn)
        sp_lay.addWidget(self.vision_btn)
        sp_lay.addWidget(self.stop_btn)
        sp_lay.addWidget(self.send_btn)
        tb.addWidget(search_pill)

        # Pinned Windows Taskbar App Icons
        for ic_kind, act_key, tip in self.PINNED_TASKBAR_APPS:
            pbtn = QPushButton()
            pbtn.setFixedSize(36, 36)
            pbtn.setCursor(Qt.PointingHandCursor)
            pbtn.setIcon(make_desktop_app_icon(ic_kind, 24))
            pbtn.setIconSize(QSize(24, 24))
            pbtn.setToolTip(tip)
            pbtn.setStyleSheet(
                "QPushButton { background: transparent; border-radius: 6px; border: none; }"
                "QPushButton:hover { background-color: rgba(0, 217, 255, 0.18); }"
            )
            pbtn.clicked.connect(lambda _c=False, k=act_key: self.desktop_shortcut_requested.emit(k))
            tb.addWidget(pbtn)

        tb.addStretch(1)

        # Right System Tray (Chevron, Wi-Fi, Audio, Live Clock & Date, Bell)
        tray_up = QPushButton("⌃")
        tray_up.setFixedSize(22, 28)
        tray_up.setToolTip("System Hardware Telemetry")
        tray_up.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #C6EEFF; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0, 217, 255, 0.14); border-radius: 4px; }"
        )
        tray_up.clicked.connect(lambda: self.command_shortcut_requested.emit("control_system"))

        self.wifi_btn = QPushButton()
        self.wifi_btn.setFixedSize(26, 28)
        self.wifi_btn.setIcon(make_desktop_app_icon("wifi", 18))
        self.wifi_btn.setToolTip("Network Telemetry")
        self.wifi_btn.setStyleSheet("background: transparent; border: none;")
        self.wifi_btn.clicked.connect(lambda: self.command_shortcut_requested.emit("tactical_scan"))

        self.audio_btn = QPushButton()
        self.audio_btn.setFixedSize(26, 28)
        self.audio_btn.setIcon(make_desktop_app_icon("speaker", 18))
        self.audio_btn.setToolTip("System Audio & Voice")
        self.audio_btn.setStyleSheet("background: transparent; border: none;")
        self.audio_btn.clicked.connect(lambda: self.command_shortcut_requested.emit("control_system"))

        clock_box = QWidget()
        clock_box.setStyleSheet("background: transparent;")
        cb_lay = QVBoxLayout(clock_box)
        cb_lay.setContentsMargins(4, 2, 4, 2)
        cb_lay.setSpacing(0)
        self.tray_time_lbl = QLabel("--:-- --")
        self.tray_time_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tray_time_lbl.setStyleSheet("color: #F2FAFF; font-size: 11px; font-weight: 600; background: transparent;")
        self.tray_date_lbl = QLabel("---")
        self.tray_date_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tray_date_lbl.setStyleSheet("color: #AEE2FA; font-size: 10px; background: transparent;")
        cb_lay.addWidget(self.tray_time_lbl)
        cb_lay.addWidget(self.tray_date_lbl)

        self.bell_btn = QPushButton()
        self.bell_btn.setFixedSize(28, 30)
        self.bell_btn.setCursor(Qt.PointingHandCursor)
        self.bell_btn.setIcon(make_desktop_app_icon("bell", 18))
        self.bell_btn.setToolTip("Toggle Conversation Feed & Notifications")
        self.bell_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 6px; }"
            "QPushButton:hover { background: rgba(0, 217, 255, 0.16); }"
        )
        self.bell_btn.clicked.connect(self.toggle_feed_page)

        tb.addWidget(tray_up)
        tb.addWidget(self.wifi_btn)
        tb.addWidget(self.audio_btn)
        tb.addWidget(clock_box)
        tb.addWidget(self.bell_btn)
        root.addWidget(self.taskbar)

    def _open_start_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            """
            QMenu {
                background-color: rgba(6, 16, 34, 0.96);
                color: #ECF8FF;
                border: 1px solid rgba(0, 217, 255, 0.55);
                border-radius: 10px;
                padding: 6px;
                font-size: 12px;
            }
            QMenu::item {
                padding: 7px 16px;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: rgba(0, 217, 255, 0.24);
                color: #FFFFFF;
            }
            """
        )
        for label, key in [
            ("Tactical Diagnostic Scan", "tactical_scan"),
            ("Manage Files", "manage_files"),
            ("Open Apps & Automation", "open_apps"),
            ("System & Audio Control", "control_system"),
            ("Conversation History & PC Info", "get_information"),
            ("Weapons Status (Cyber Armory)", "weapons_status"),
            ("Settings (Appearance / AI / Voice)", "settings"),
        ]:
            act = menu.addAction(label)
            act.triggered.connect(lambda _c=False, k=key: self.command_shortcut_requested.emit(k))

        menu.addSeparator()
        act_roast = menu.addAction("Disengage Roast Mode" if self._roast_active else "Engage Roast Mode")
        act_roast.triggered.connect(self.roast_requested.emit)
        act_orig = menu.addAction("Switch to Original Interface")
        act_orig.triggered.connect(lambda: self.switch_interface_requested.emit("original"))
        menu.addSeparator()
        act_exit = menu.addAction("Exit Rocket Raccoon")
        act_exit.triggered.connect(self.close_requested.emit)

        pos = self.start_btn.mapToGlobal(self.start_btn.rect().topLeft())
        pos.setY(pos.y() - menu.sizeHint().height() - 6)
        menu.exec(pos)

    def _refresh_tray(self) -> None:
        now = datetime.now()
        self.tray_time_lbl.setText(now.strftime("%I:%M %p").lstrip("0"))
        self.tray_date_lbl.setText(now.strftime("%b %d, %Y"))
        try:
            data = self.system_ctrl.get_live_hud_telemetry()
            net = "Online" if data.get("network_online") else "Offline"
            self.wifi_btn.setToolTip(
                f"Network {net} • CPU {data.get('cpu_percent')}% • RAM {data.get('ram_percent')}%"
            )
        except Exception:
            pass

    def _style_roast_btn(self, active: bool) -> None:
        if active:
            self.tb_roast_btn.setStyleSheet(
                "QPushButton { background-color: rgba(255, 48, 79, 0.30); color: #FFFFFF; "
                "border: 1.2px solid #FF304F; border-radius: 13px; padding: 0 9px; "
                "font-size: 10px; font-weight: 800; }"
            )
        else:
            self.tb_roast_btn.setStyleSheet(
                "QPushButton { background-color: rgba(6, 22, 44, 0.72); color: #00D9FF; "
                "border: 1px solid rgba(0, 217, 255, 0.36); border-radius: 13px; padding: 0 9px; "
                "font-size: 10px; font-weight: 800; }"
                "QPushButton:hover { border-color: #FF304F; color: #FFD6DE; }"
            )

    # --- Shared State Contract Matching HomeChatWidget -------------------------

    def set_online_status(self, text: str, online: bool, tooltip: str = "") -> None:
        self._online = online
        self.status_badge.setText(text)
        col = "#00F5C4" if online else "#82DCFF"
        border = "rgba(0, 245, 196, 0.50)" if online else "rgba(0, 217, 255, 0.30)"
        self.status_badge.setStyleSheet(
            f"color: {col}; font-size: 10px; font-weight: 700; letter-spacing: 0.8px; "
            f"background: rgba(6, 18, 36, 0.72); border: 1px solid {border}; border-radius: 10px; padding: 2px 9px;"
        )
        if tooltip:
            self.status_badge.setToolTip(tooltip)

    def set_roast_active(self, active: bool) -> None:
        self._roast_active = active
        self._style_roast_btn(active)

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

    def set_speaking_ui(self, speaking: bool) -> None:
        self._speaking = speaking
        self.stop_btn.setVisible(self._busy or self._speaking)

    def set_listening_ui(self, listening: bool) -> None:
        self._listening = listening
        self.mic_btn.set_listening(listening)

    def set_vision_state(self, state: str, detail: str = "", quality: str = "balanced") -> None:
        st = (state or VISION_OFF).upper()
        self.vision_btn.set_vision_state(st, detail)
        if st == VISION_ACTIVE:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("● LIVE VISION")
            self.vision_badge_lbl.setStyleSheet("color: #00F5C4; font-size: 11px; font-weight: 800; background: transparent;")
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
            self.vision_badge_lbl.setStyleSheet("color: #FF304F; font-size: 11px; font-weight: 800; background: transparent;")
            self.vision_activity_lbl.setText(detail or "Vision error")
        else:
            self.vision_live_bar.setVisible(False)

    def set_vision_activity(self, summary: str) -> None:
        if summary and self.vision_live_bar.isVisible():
            self.vision_activity_lbl.setText(summary)

    def toggle_feed_page(self) -> None:
        self.center_stack.setCurrentIndex(1 if self.center_stack.currentIndex() == 0 else 0)

    def load_messages(self, messages: list[dict[str, str]], show_banner: bool = False) -> None:
        while self.feed_layout.count() > 1:
            item = self.feed_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        last_assistant = ""
        for msg in messages:
            self._append_bubble(msg["role"], msg["content"], [])
            if msg["role"] == "assistant":
                last_assistant = msg["content"]
        if show_banner and last_assistant:
            self.current_response_label.setText(last_assistant[:260])
            self.response_banner.setVisible(True)
        else:
            self.current_response_label.setText("")
            self.response_banner.setVisible(False)

    def append_message(self, role: str, content: str, tools: list[str] | None = None) -> None:
        self._append_bubble(role, content, tools or [])
        if role == "assistant":
            self.current_response_label.setText(content)
            self.response_banner.setVisible(bool(content.strip()))
        QTimer.singleShot(
            20,
            lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()),
        )

    def _append_bubble(self, role: str, content: str, tools: list[str]) -> None:
        row = QHBoxLayout()
        bubble = QFrame()
        b_lay = QVBoxLayout(bubble)
        b_lay.setContentsMargins(12, 8, 12, 8)
        b_lay.setSpacing(4)
        is_user = role == "user"
        bubble.setStyleSheet(
            "QFrame { background-color: rgba(8, 123, 255, 0.22); border: 1px solid rgba(0, 217, 255, 0.48); border-radius: 10px; }"
            if is_user
            else "QFrame { background-color: rgba(4, 15, 32, 0.90); border: 1px solid rgba(0, 217, 255, 0.35); border-radius: 10px; }"
        )
        hdr = QLabel("YOU" if is_user else "ROCKET HOLOGRAM")
        hdr.setStyleSheet(
            f"font-size: 10px; font-weight: 800; letter-spacing: 1px; border: none; "
            f"color: {'#98EEFF' if is_user else '#00D9FF'}; background: transparent;"
        )
        body = QLabel(content)
        body.setWordWrap(True)
        body.setStyleSheet("color: #F4FAFF; font-size: 12.5px; border: none; background: transparent;")
        b_lay.addWidget(hdr)
        b_lay.addWidget(body)
        if tools:
            t_lbl = QLabel(f"Systems: {', '.join(tools)}")
            t_lbl.setStyleSheet("font-size: 10px; color: #7FD4F0; border: none; background: transparent;")
            b_lay.addWidget(t_lbl)
        if is_user:
            row.addStretch(1)
            row.addWidget(bubble)
        else:
            row.addWidget(bubble)
            row.addStretch(1)
        self.feed_layout.insertLayout(self.feed_layout.count() - 1, row)

    def _on_send_clicked(self) -> None:
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self.send_requested.emit(text)
