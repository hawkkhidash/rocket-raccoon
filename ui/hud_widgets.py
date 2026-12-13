"""ROCKET AI — Futuristic Tactical HUD Primitives, Vector Icons & Backdrop."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget


def make_tactical_icon(kind: str, color: str = "#00D9FF", size: int = 20) -> QIcon:
    """Render crisp cyan/red vector HUD icons with zero external SVG dependency."""
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2.0, 2.0)

    c = QColor(color)
    pen = QPen(c, 1.55, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    m = 3.0
    s = float(size) - m * 2.0
    cx = float(size) * 0.5
    cy = float(size) * 0.5

    if kind == "scan":
        # Tactical reticle / target crosshair
        p.drawEllipse(QPointF(cx, cy), s * 0.36, s * 0.36)
        p.drawEllipse(QPointF(cx, cy), s * 0.12, s * 0.12)
        p.drawLine(QPointF(m, cy), QPointF(cx - s * 0.22, cy))
        p.drawLine(QPointF(cx + s * 0.22, cy), QPointF(size - m, cy))
        p.drawLine(QPointF(cx, m), QPointF(cx, cy - s * 0.22))
        p.drawLine(QPointF(cx, cy + s * 0.22), QPointF(cx, size - m))
    elif kind == "apps":
        # 2x2 grid of apps
        gap = 2.6
        cell = (s - gap * 2) / 3.0
        for r in range(3):
            for col in range(3):
                p.drawRect(QRectF(m + col * (cell + gap), m + r * (cell + gap), cell, cell))
    elif kind == "system":
        # Desktop monitor + stand
        p.drawRoundedRect(QRectF(m, m + 1.0, s, s * 0.68), 1.8, 1.8)
        p.drawLine(QPointF(cx - s * 0.16, size - m - 1.0), QPointF(cx + s * 0.16, size - m - 1.0))
        p.drawLine(QPointF(cx, m + 1.0 + s * 0.68), QPointF(cx, size - m - 1.0))
    elif kind == "weapons":
        # Stylized cyber-defense / blaster silhouette
        path = QPainterPath()
        path.moveTo(m, cy - 1.5)
        path.lineTo(size - m - 1.0, cy - 1.5)
        path.lineTo(size - m - 1.0, cy + 1.5)
        path.lineTo(cx + 1.5, cy + 1.5)
        path.lineTo(cx - 0.5, size - m - 1.0)
        path.lineTo(m + 2.5, size - m - 1.0)
        path.lineTo(m + 4.0, cy + 1.5)
        path.lineTo(m, cy + 1.5)
        path.closeSubpath()
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 42))
        p.drawPath(path)
    elif kind == "info":
        # Document / telemetry sheet
        p.drawRoundedRect(QRectF(m + 1.5, m, s - 3.0, s), 1.8, 1.8)
        p.drawLine(QPointF(m + 4.5, m + 4.5), QPointF(size - m - 4.5, m + 4.5))
        p.drawLine(QPointF(m + 4.5, cy), QPointF(size - m - 4.5, cy))
        p.drawLine(QPointF(m + 4.5, cy + 3.5), QPointF(size - m - 6.0, cy + 3.5))
    elif kind == "files":
        # Tactical folder
        path = QPainterPath()
        path.moveTo(m, m + 2.0)
        path.lineTo(cx - 1.0, m + 2.0)
        path.lineTo(cx + 1.5, m + 4.5)
        path.lineTo(size - m, m + 4.5)
        path.lineTo(size - m, size - m - 1.0)
        path.lineTo(m, size - m - 1.0)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "automate":
        # Precision gear icon
        p.drawEllipse(QPointF(cx, cy), s * 0.24, s * 0.24)
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(
                QPointF(cx + math.cos(a) * s * 0.30, cy + math.sin(a) * s * 0.30),
                QPointF(cx + math.cos(a) * s * 0.44, cy + math.sin(a) * s * 0.44),
            )
    elif kind == "mic":
        # Capsule mic + arc + stem
        p.drawRoundedRect(QRectF(cx - 2.8, m, 5.6, s * 0.56), 2.8, 2.8)
        p.drawArc(QRectF(cx - 5.2, cy - 3.2, 10.4, 9.6), 195 * 16, 150 * 16)
        p.drawLine(QPointF(cx, cy + 6.4), QPointF(cx, size - m))
        p.drawLine(QPointF(cx - 3.5, size - m), QPointF(cx + 3.5, size - m))
    elif kind == "vision":
        # Holographic eye
        path = QPainterPath()
        path.moveTo(m, cy)
        path.quadTo(cx, m + 1.5, size - m, cy)
        path.quadTo(cx, size - m - 1.5, m, cy)
        p.drawPath(path)
        p.drawEllipse(QPointF(cx, cy), 2.8, 2.8)
    elif kind == "send":
        # Chevron arrow
        poly = QPolygonF([QPointF(m, m + 1.5), QPointF(size - m, cy), QPointF(m, size - m - 1.5), QPointF(cx - 1.0, cy)])
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 65))
        p.drawPolygon(poly)
    elif kind == "settings":
        for i, ratio in enumerate((0.25, 0.72, 0.44)):
            y = m + 3.0 + i * (s - 6.0) / 2.0
            kx = m + s * ratio
            p.drawLine(QPointF(m, y), QPointF(size - m, y))
            p.setBrush(QColor("#020812"))
            p.drawEllipse(QPointF(kx, y), 2.0, 2.0)
            p.setBrush(Qt.NoBrush)
    elif kind == "calendar":
        p.drawRoundedRect(QRectF(m + 0.8, m + 2.0, s - 1.6, s - 2.0), 1.6, 1.6)
        p.drawLine(QPointF(m + 1.2, m + 5.5), QPointF(size - m - 1.2, m + 5.5))
        p.drawLine(QPointF(cx - 2.5, m), QPointF(cx - 2.5, m + 3.0))
        p.drawLine(QPointF(cx + 2.5, m), QPointF(cx + 2.5, m + 3.0))
    elif kind == "clock":
        p.drawEllipse(QPointF(cx, cy), s * 0.42, s * 0.42)
        p.drawLine(QPointF(cx, cy), QPointF(cx, cy - s * 0.24))
        p.drawLine(QPointF(cx, cy), QPointF(cx + s * 0.22, cy + s * 0.08))
    elif kind == "weather":
        # Stylized cyber cloud + sun
        p.drawArc(QRectF(cx - 0.5, m + 0.5, 6.0, 6.0), -20 * 16, 220 * 16)
        p.drawRoundedRect(QRectF(m + 0.8, cy - 0.5, s - 2.5, s * 0.36), 3.0, 3.0)
    elif kind == "location":
        path = QPainterPath()
        path.moveTo(cx, size - m)
        path.quadTo(m + 1.5, cy, cx - 4.2, cy - 2.0)
        path.arcTo(QRectF(cx - 4.2, m, 8.4, 8.4), 180, -180)
        path.quadTo(size - m - 1.5, cy, cx, size - m)
        p.drawPath(path)
        p.drawEllipse(QPointF(cx, m + 4.0), 1.6, 1.6)

    p.end()
    return QIcon(pix)


class CommandStageBackdrop(QFrame):
    """Deep dark-cyber command centre backdrop with perspective floor & subtle city light bokeh (cached)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cached_bg: QPixmap | None = None
        self._cached_key: tuple[int, int, float, str] | None = None
        self._quality = "balanced"

    def set_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        if q != self._quality:
            self._quality = q
            self._cached_key = None
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        dpr = float(self.devicePixelRatioF())
        key = (self.width(), self.height(), dpr, self._quality)
        if self._cached_bg is None or self._cached_key != key:
            self._cached_bg = self._render_backdrop(self.width(), self.height(), dpr, self._quality)
            self._cached_key = key

        painter = QPainter(self)
        clip = event.rect()
        src = QRectF(clip.x() * dpr, clip.y() * dpr, clip.width() * dpr, clip.height() * dpr)
        painter.drawPixmap(QRectF(clip), self._cached_bg, src)

    @staticmethod
    def _render_backdrop(width: int, height: int, dpr: float, quality: str) -> QPixmap:
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(width), float(height)
        bounds = QRectF(0, 0, w, h)

        # Deep obsidian midnight gradient
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#020812"))
        bg.setColorAt(0.45, QColor("#030E20"))
        bg.setColorAt(0.76, QColor("#041229"))
        bg.setColorAt(1.0, QColor("#01050C"))
        p.fillRect(bounds, bg)

        # Subtle stylized dark server/skyline silhouette pillars behind HUD
        if quality != "low":
            p.save()
            p.setPen(Qt.NoPen)
            pillars = [
                (0.05, 0.045, 0.14, 0.72),
                (0.11, 0.055, 0.22, 0.74),
                (0.19, 0.042, 0.26, 0.74),
                (0.26, 0.052, 0.19, 0.72),
                (0.68, 0.052, 0.20, 0.72),
                (0.75, 0.045, 0.15, 0.74),
                (0.82, 0.060, 0.24, 0.74),
                (0.90, 0.055, 0.16, 0.72),
            ]
            for px, pw, py_top, py_bot in pillars:
                col_g = QLinearGradient(0, h * py_top, 0, h * py_bot)
                col_g.setColorAt(0.0, QColor(8, 52, 96, 36))
                col_g.setColorAt(0.6, QColor(5, 28, 58, 55))
                col_g.setColorAt(1.0, QColor(2, 8, 18, 0))
                p.setBrush(col_g)
                p.drawRect(QRectF(w * px, h * py_top, w * pw, h * (py_bot - py_top)))
                # Faint cyan vertical edge highlight on tower
                p.setPen(QPen(QColor(0, 217, 255, 22), 1.0))
                p.drawLine(QPointF(w * px, h * py_top), QPointF(w * px, h * py_bot))
                # Tiny warm amber/red bokeh lights on far cyber buildings (matching reference depth)
                p.setPen(Qt.NoPen)
                for row_f in (0.32, 0.44, 0.56):
                    p.setBrush(QColor(255, 165, 60, 28))
                    p.drawRect(QRectF(w * (px + pw * 0.25), h * row_f, w * 0.008, 2.2))
                    p.setBrush(QColor(0, 217, 255, 32))
                    p.drawRect(QRectF(w * (px + pw * 0.62), h * (row_f + 0.04), w * 0.008, 2.2))
            p.restore()

        # Central cyan + subtle blue volumetric glow behind Rocket
        c_glow = QRadialGradient(QPointF(w * 0.50, h * 0.44), w * 0.34)
        c_glow.setColorAt(0.0, QColor(0, 217, 255, 58))
        c_glow.setColorAt(0.42, QColor(8, 123, 255, 34))
        c_glow.setColorAt(1.0, QColor(2, 8, 18, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(c_glow)
        p.drawRect(bounds)

        # Top architectural cyan perspective beams (like reference ceiling rails)
        for x0, x1, alpha in [(0.02, 0.24, 90), (0.98, 0.76, 90), (0.16, 0.36, 40), (0.84, 0.64, 40)]:
            g = QLinearGradient(w * x0, 0, w * x1, h * 0.14)
            g.setColorAt(0.0, QColor(0, 217, 255, alpha))
            g.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(QPen(g, 1.8))
            p.drawLine(QPointF(w * x0, 0), QPointF(w * x1, h * 0.14))

        # Reflective metallic command floor (y = 74%..100%)
        floor_y = h * 0.76
        floor_g = QLinearGradient(0, floor_y, 0, h)
        floor_g.setColorAt(0.0, QColor(2, 10, 24, 0))
        floor_g.setColorAt(0.28, QColor(3, 15, 36, 200))
        floor_g.setColorAt(0.75, QColor(4, 20, 44, 242))
        floor_g.setColorAt(1.0, QColor(1, 5, 12, 255))
        p.setPen(Qt.NoPen)
        p.setBrush(floor_g)
        p.drawRect(QRectF(0, floor_y, w, h - floor_y))

        # Perspective cyan grid lines on floor
        cx = w * 0.50
        for deg in range(-70, 75, 14):
            rad = math.radians(deg)
            x_end = cx + math.sin(rad) * w * 0.68
            lg = QLinearGradient(cx, floor_y + h * 0.02, x_end, h)
            lg.setColorAt(0.0, QColor(0, 217, 255, 42))
            lg.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(QPen(lg, 1.0))
            p.drawLine(QPointF(cx, floor_y + h * 0.02), QPointF(x_end, h))

        # Horizon cyan floor sheen + subtle Rocket-red lateral accent reflection under side panels
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)
        for rx, ry, rxs, rys, col in [
            (0.50, 0.87, 0.28, 0.08, QColor(0, 217, 255, 82)),
            (0.50, 0.94, 0.22, 0.05, QColor(8, 123, 255, 95)),
            (0.18, 0.90, 0.14, 0.05, QColor(0, 180, 255, 44)),
            (0.82, 0.90, 0.14, 0.05, QColor(0, 180, 255, 44)),
            (0.32, 0.93, 0.09, 0.04, QColor(255, 48, 79, 46)),
            (0.68, 0.93, 0.09, 0.04, QColor(255, 48, 79, 46)),
        ]:
            rg = QRadialGradient(QPointF(w * rx, h * ry), w * rxs)
            rg.setColorAt(0.0, col)
            c0 = QColor(col)
            c0.setAlpha(0)
            rg.setColorAt(1.0, c0)
            p.setBrush(rg)
            p.drawEllipse(QPointF(w * rx, h * ry), w * rxs, h * rys)
        p.restore()

        # Subtle sharp outer cyber border
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 217, 255, 130), 1.4))
        p.drawRect(1, 1, int(w) - 2, int(h) - 2)
        p.end()
        return pix


class TacticalHudPanel(QFrame):
    """Chamfered transparent navy glass HUD panel with glowing cyan rim & optional red alert accent."""

    def __init__(
        self,
        title: str = "",
        angle_side: str = "left",
        red_trim: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._angle_side = angle_side
        self._red_trim = red_trim
        self._alert_state = "normal"  # normal | active | error
        self.setAttribute(Qt.WA_TranslucentBackground)

    def set_title(self, title: str) -> None:
        if title != self._title:
            self._title = title
            self.update()

    def set_alert_state(self, state: str) -> None:
        if state != self._alert_state:
            self._alert_state = state
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        if w < 12 or h < 12:
            return

        chamfer = 14.0
        tilt = 9.0
        if self._angle_side == "left":
            # Left HUD panel: slightly raised outer-top corner giving holographic wrap-around depth
            poly = QPolygonF([
                QPointF(chamfer, 2.0),
                QPointF(w - 2.0, 2.0 + tilt),
                QPointF(w - 2.0, h - chamfer),
                QPointF(w - chamfer, h - 2.0),
                QPointF(2.0, h - 2.0 - tilt * 0.3),
                QPointF(2.0, chamfer),
            ])
        elif self._angle_side == "right":
            poly = QPolygonF([
                QPointF(2.0, 2.0 + tilt),
                QPointF(w - chamfer, 2.0),
                QPointF(w - 2.0, chamfer),
                QPointF(w - 2.0, h - 2.0 - tilt * 0.3),
                QPointF(chamfer, h - 2.0),
                QPointF(2.0, h - chamfer),
            ])
        else:
            poly = QPolygonF([
                QPointF(chamfer, 2.0),
                QPointF(w - chamfer, 2.0),
                QPointF(w - 2.0, chamfer),
                QPointF(w - 2.0, h - chamfer),
                QPointF(w - chamfer, h - 2.0),
                QPointF(chamfer, h - 2.0),
                QPointF(2.0, h - chamfer),
                QPointF(2.0, chamfer),
            ])

        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor(5, 19, 40, 204))
        bg.setColorAt(0.65, QColor(4, 13, 28, 194))
        bg.setColorAt(1.0, QColor(2, 9, 20, 212))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawPolygon(poly)

        # Rim lighting border
        if self._alert_state == "error":
            rim_primary = QColor("#FF304F")
            rim_secondary = QColor("#FF6078")
        elif self._alert_state == "active":
            rim_primary = QColor("#00F0FF")
            rim_secondary = QColor("#087BFF")
        else:
            rim_primary = QColor("#00D9FF")
            rim_secondary = QColor("#087BFF")

        rim = QLinearGradient(0, 0, w, h)
        rim.setColorAt(0.0, QColor(rim_primary.red(), rim_primary.green(), rim_primary.blue(), 220))
        rim.setColorAt(0.55, QColor(rim_secondary.red(), rim_secondary.green(), rim_secondary.blue(), 125))
        rim.setColorAt(1.0, QColor(rim_primary.red(), rim_primary.green(), rim_primary.blue(), 185))

        # Outer soft bloom stroke
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(rim_primary.red(), rim_primary.green(), rim_primary.blue(), 42), 5.0))
        p.drawPolygon(poly)
        # Crisp laser line border
        p.setPen(QPen(rim, 1.45))
        p.drawPolygon(poly)

        # Top glowing cyan/red laser tab bar
        top_y = 2.0 if self._angle_side == "left" else (2.0 + tilt * 0.45)
        bar_col = QColor("#FF304F") if self._red_trim else rim_primary
        p.setPen(QPen(bar_col, 2.2))
        if self._angle_side == "left":
            p.drawLine(QPointF(chamfer + 6.0, top_y + 1.0), QPointF(w * 0.42, top_y + 3.5))
        elif self._angle_side == "right":
            p.drawLine(QPointF(w * 0.58, top_y + 1.0), QPointF(w - chamfer - 6.0, 3.0))
        else:
            p.drawLine(QPointF(chamfer + 8.0, 2.0), QPointF(w * 0.35, 2.0))


class TacticalCommandButton(QPushButton):
    """Reference-style icon + uppercase tactical command shortcut button."""

    def __init__(self, icon_kind: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(label, parent)
        self._icon_kind = icon_kind
        self._armed = False
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(31)
        self._apply_icon()
        self._update_style()

    def set_armed(self, armed: bool) -> None:
        if armed != self._armed:
            self._armed = armed
            self._apply_icon()
            self._update_style()

    def _apply_icon(self) -> None:
        col = "#FF4D6A" if self._armed else "#00D9FF"
        self.setIcon(make_tactical_icon(self._icon_kind, col, 18))

    def _update_style(self) -> None:
        if self._armed:
            self.setStyleSheet(
                """
                QPushButton {
                    background-color: rgba(255, 48, 79, 0.22);
                    color: #FFE4EA;
                    border: 1px solid rgba(255, 48, 79, 0.80);
                    border-left: 3px solid #FF304F;
                    border-radius: 5px;
                    padding: 4px 10px;
                    text-align: left;
                    font-size: 11.5px;
                    font-weight: 700;
                    letter-spacing: 1.0px;
                }
                QPushButton:hover {
                    background-color: rgba(255, 48, 79, 0.36);
                    color: #FFFFFF;
                }
                """
            )
        else:
            self.setStyleSheet(
                """
                QPushButton {
                    background-color: rgba(8, 30, 62, 0.36);
                    color: #DDF4FF;
                    border: 1px solid rgba(0, 217, 255, 0.16);
                    border-left: 2px solid rgba(0, 217, 255, 0.55);
                    border-radius: 5px;
                    padding: 4px 10px;
                    text-align: left;
                    font-size: 11.5px;
                    font-weight: 700;
                    letter-spacing: 1.0px;
                }
                QPushButton:hover {
                    background-color: rgba(0, 217, 255, 0.20);
                    border: 1px solid rgba(0, 217, 255, 0.80);
                    border-left: 3px solid #00D9FF;
                    color: #FFFFFF;
                }
                QPushButton:pressed {
                    background-color: rgba(8, 123, 255, 0.35);
                }
                """
            )


class CyanTelemetryBar(QWidget):
    """Crisp horizontal glowing neon progress bar matching SYSTEM STATUS in the reference."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pct = 0.0
        self._label = label
        self.setMinimumHeight(22)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self.name_lbl = QLabel(label)
        self.name_lbl.setFixedWidth(74)
        self.name_lbl.setStyleSheet(
            "color: #BAEFFF; font-size: 11px; font-weight: 700; letter-spacing: 0.9px; background: transparent;"
        )

        self.track = _GlowBarTrack()
        self.val_lbl = QLabel("0%")
        self.val_lbl.setFixedWidth(44)
        self.val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.val_lbl.setStyleSheet(
            "color: #F4FAFF; font-size: 11.5px; font-weight: 700; background: transparent;"
        )

        row.addWidget(self.name_lbl)
        row.addWidget(self.track, 1)
        row.addWidget(self.val_lbl)

    def set_value(self, percent: float, detail_tooltip: str = "") -> None:
        val = max(0.0, min(100.0, float(percent)))
        self._pct = val
        self.val_lbl.setText(f"{int(round(val))}%")
        self.track.set_value(val)
        if detail_tooltip:
            self.setToolTip(detail_tooltip)


class _GlowBarTrack(QWidget):
    """Horizontal cyan progress track with glowing tip."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._val = 0.0
        self.setFixedHeight(8)

    def set_value(self, val: float) -> None:
        if abs(val - self._val) >= 0.4:
            self._val = val
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(8, 123, 255, 42))
        p.drawRoundedRect(QRectF(0, 0, w, h), 3.5, 3.5)

        if self._val > 0.5:
            fw = max(6.0, w * (self._val / 100.0))
            if self._val >= 90.0:
                grad = QLinearGradient(0, 0, fw, 0)
                grad.setColorAt(0.0, QColor("#FF304F"))
                grad.setColorAt(1.0, QColor("#FF7A8F"))
            else:
                grad = QLinearGradient(0, 0, fw, 0)
                grad.setColorAt(0.0, QColor("#087BFF"))
                grad.setColorAt(1.0, QColor("#00D9FF"))
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(0, 0, fw, h), 3.5, 3.5)
            # Crisp tip spark
            p.setBrush(QColor("#E8FCFF"))
            p.drawEllipse(QPointF(fw - 2.0, h * 0.5), 2.2, 2.2)


class TacticalMicroStatusPill(QFrame):
    """Compact translucent chamfered status pill for top-left / top-right corner."""

    def __init__(self, text: str = "● OFFLINE (LOCAL)", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._online = False
        self.setFixedHeight(26)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 2, 10, 2)
        self.lbl = QLabel(text)
        self.lbl.setStyleSheet(
            "color: #9BE8FF; font-size: 10.5px; font-weight: 800; letter-spacing: 0.9px; background: transparent;"
        )
        lay.addWidget(self.lbl)
        self._refresh_style()

    def set_online_state(self, text: str, online: bool) -> None:
        self._online = online
        self.lbl.setText(text)
        self._refresh_style()

    def _refresh_style(self) -> None:
        col = "#00F5C4" if self._online else "#9BE8FF"
        border = "rgba(0, 245, 196, 0.60)" if self._online else "rgba(0, 217, 255, 0.38)"
        self.lbl.setStyleSheet(
            f"color: {col}; font-size: 10.5px; font-weight: 800; letter-spacing: 0.9px; background: transparent;"
        )
        self.setStyleSheet(
            f"QFrame {{ background-color: rgba(4, 15, 32, 0.78); border: 1px solid {border}; border-radius: 13px; }}"
        )
