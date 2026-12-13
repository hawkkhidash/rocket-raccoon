"""ROCKET AI — 1080p HiDPI Tactical HUD Primitives, Smooth Cinematic Bokeh Backdrop & Vector Icons."""

from __future__ import annotations

import math
import random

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
    """Render 3x supersampled crisp vector HUD icons for 1080p/HiDPI sharpness."""
    scale = 3.0
    pix = QPixmap(int(size * scale), int(size * scale))
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.scale(scale, scale)

    c = QColor(color)
    pen = QPen(c, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    m = 3.0
    s = float(size) - m * 2.0
    cx = float(size) * 0.5
    cy = float(size) * 0.5

    if kind == "scan":
        p.drawEllipse(QPointF(cx, cy), s * 0.36, s * 0.36)
        p.drawEllipse(QPointF(cx, cy), s * 0.12, s * 0.12)
        p.drawLine(QPointF(m, cy), QPointF(cx - s * 0.22, cy))
        p.drawLine(QPointF(cx + s * 0.22, cy), QPointF(size - m, cy))
        p.drawLine(QPointF(cx, m), QPointF(cx, cy - s * 0.22))
        p.drawLine(QPointF(cx, cy + s * 0.22), QPointF(cx, size - m))
    elif kind == "apps":
        gap = 2.6
        cell = (s - gap * 2) / 3.0
        for r in range(3):
            for col in range(3):
                p.drawRect(QRectF(m + col * (cell + gap), m + r * (cell + gap), cell, cell))
    elif kind == "system":
        p.drawRoundedRect(QRectF(m, m + 1.0, s, s * 0.68), 1.8, 1.8)
        p.drawLine(QPointF(cx - s * 0.16, size - m - 1.0), QPointF(cx + s * 0.16, size - m - 1.0))
        p.drawLine(QPointF(cx, m + 1.0 + s * 0.68), QPointF(cx, size - m - 1.0))
    elif kind == "weapons":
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
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 55))
        p.drawPath(path)
    elif kind == "info":
        p.drawRoundedRect(QRectF(m + 1.5, m, s - 3.0, s), 1.8, 1.8)
        p.drawLine(QPointF(m + 4.5, m + 4.5), QPointF(size - m - 4.5, m + 4.5))
        p.drawLine(QPointF(m + 4.5, cy), QPointF(size - m - 4.5, cy))
        p.drawLine(QPointF(m + 4.5, cy + 3.5), QPointF(size - m - 6.0, cy + 3.5))
    elif kind == "files":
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
        p.drawEllipse(QPointF(cx, cy), s * 0.24, s * 0.24)
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(
                QPointF(cx + math.cos(a) * s * 0.30, cy + math.sin(a) * s * 0.30),
                QPointF(cx + math.cos(a) * s * 0.44, cy + math.sin(a) * s * 0.44),
            )
    elif kind == "mic":
        p.drawRoundedRect(QRectF(cx - 2.8, m, 5.6, s * 0.56), 2.8, 2.8)
        p.drawArc(QRectF(cx - 5.2, cy - 3.2, 10.4, 9.6), 195 * 16, 150 * 16)
        p.drawLine(QPointF(cx, cy + 6.4), QPointF(cx, size - m))
        p.drawLine(QPointF(cx - 3.5, size - m), QPointF(cx + 3.5, size - m))
    elif kind == "vision":
        path = QPainterPath()
        path.moveTo(m, cy)
        path.quadTo(cx, m + 1.5, size - m, cy)
        path.quadTo(cx, size - m - 1.5, m, cy)
        p.drawPath(path)
        p.drawEllipse(QPointF(cx, cy), 2.8, 2.8)
    elif kind == "send":
        poly = QPolygonF([QPointF(m, m + 1.5), QPointF(size - m, cy), QPointF(m, size - m - 1.5), QPointF(cx - 1.0, cy)])
        p.setBrush(QColor(c.red(), c.green(), c.blue(), 80))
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
    """True HiDPI smooth cinematic bokeh command-room atmosphere (zero jagged pixels or brick rects)."""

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
        dpr = max(1.0, float(self.devicePixelRatioF()))
        key = (self.width(), self.height(), dpr, self._quality)
        if self._cached_bg is None or self._cached_key != key:
            self._cached_bg = self._render_backdrop(self.width(), self.height(), dpr, self._quality)
            self._cached_key = key

        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        clip = event.rect()
        src = QRectF(clip.x() * dpr, clip.y() * dpr, clip.width() * dpr, clip.height() * dpr)
        painter.drawPixmap(QRectF(clip), self._cached_bg, src)

    @staticmethod
    def _render_backdrop(width: int, height: int, dpr: float, quality: str) -> QPixmap:
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = float(width), float(height)
        bounds = QRectF(0, 0, w, h)

        # Silk-smooth deep midnight obsidian base
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#020812"))
        bg.setColorAt(0.45, QColor("#031024"))
        bg.setColorAt(0.75, QColor("#051731"))
        bg.setColorAt(1.0, QColor("#01050B"))
        p.fillRect(bounds, bg)

        # Soft out-of-focus cinematic vertical architectural glass columns & bokeh orbs (NO sharp blocky bricks!)
        if quality != "low":
            p.save()
            # Smooth vertical dark glass towers fading into depth
            towers = [
                (0.02, 0.08, 0.05, 0.77, False),
                (0.11, 0.07, 0.14, 0.77, True),
                (0.19, 0.09, 0.03, 0.77, False),
                (0.29, 0.06, 0.18, 0.77, True),
                (0.65, 0.06, 0.18, 0.77, True),
                (0.72, 0.09, 0.04, 0.77, False),
                (0.82, 0.07, 0.12, 0.77, True),
                (0.90, 0.08, 0.05, 0.77, False),
            ]
            for px, pw, y0, y1, warm in towers:
                tx, tw, ty, th = w * px, w * pw, h * y0, h * (y1 - y0)
                tg = QLinearGradient(tx, ty, tx + tw, ty + th)
                tg.setColorAt(0.0, QColor(4, 15, 34, 0))
                tg.setColorAt(0.35, QColor(5, 22, 46, 130))
                tg.setColorAt(1.0, QColor(2, 9, 20, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(tg)
                p.drawRect(QRectF(tx, ty, tw, th))

                # Vertical architectural specular rim light line
                beam = QLinearGradient(tx + tw * 0.2, ty, tx + tw * 0.2, ty + th)
                beam.setColorAt(0.0, QColor(0, 217, 255, 0))
                beam.setColorAt(0.45, QColor(255, 190, 88, 38) if warm else QColor(0, 217, 255, 42))
                beam.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(QPen(beam, 1.2))
                p.drawLine(QPointF(tx + tw * 0.2, ty), QPointF(tx + tw * 0.2, ty + th))

            # Soft photographic out-of-focus lens bokeh orbs (amber & cyan cityscape glow)
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            p.setPen(Qt.NoPen)
            rng = random.Random(108)
            bokeh_count = 32 if quality == "balanced" else 48
            for _ in range(bokeh_count):
                side_left = rng.random() < 0.5
                bx = (rng.uniform(0.02, 0.34) if side_left else rng.uniform(0.66, 0.98)) * w
                by = rng.uniform(0.10, 0.72) * h
                br = rng.uniform(10.0, 28.0)
                col = (
                    QColor(255, 178, 66, rng.randint(16, 40))
                    if rng.random() < 0.58
                    else QColor(0, 217, 255, rng.randint(18, 42))
                )
                bg_orb = QRadialGradient(QPointF(bx, by), br)
                bg_orb.setColorAt(0.0, col)
                bg_orb.setColorAt(0.55, QColor(col.red(), col.green(), col.blue(), col.alpha() // 2))
                bg_orb.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setBrush(bg_orb)
                p.drawEllipse(QPointF(bx, by), br, br)
            p.restore()

        # Central cyan atmospheric dome glow
        c_glow = QRadialGradient(QPointF(w * 0.50, h * 0.44), w * 0.38)
        c_glow.setColorAt(0.0, QColor(0, 217, 255, 92))
        c_glow.setColorAt(0.48, QColor(8, 123, 255, 40))
        c_glow.setColorAt(1.0, QColor(2, 8, 18, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(c_glow)
        p.drawRect(bounds)

        # Ceiling architectural perspective cyan rails
        for x0, x1, alpha in [(0.0, 0.30, 115), (1.0, 0.70, 115), (0.14, 0.36, 48), (0.86, 0.64, 48)]:
            g = QLinearGradient(w * x0, 0, w * x1, h * 0.15)
            g.setColorAt(0.0, QColor(0, 217, 255, alpha))
            g.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(QPen(g, 1.4))
            p.drawLine(QPointF(w * x0, 0), QPointF(w * x1, h * 0.15))

        # Smooth glossy obsidian command floor
        floor_y = h * 0.76
        floor_g = QLinearGradient(0, floor_y, 0, h)
        floor_g.setColorAt(0.0, QColor(2, 10, 24, 0))
        floor_g.setColorAt(0.24, QColor(2, 11, 24, 218))
        floor_g.setColorAt(0.70, QColor(4, 16, 36, 245))
        floor_g.setColorAt(1.0, QColor(1, 4, 10, 255))
        p.setPen(Qt.NoPen)
        p.setBrush(floor_g)
        p.drawRect(QRectF(0, floor_y, w, h - floor_y))

        cx = w * 0.50
        for deg in range(-72, 76, 12):
            rad = math.radians(deg)
            x_end = cx + math.sin(rad) * w * 0.72
            lg = QLinearGradient(cx, floor_y + h * 0.02, x_end, h)
            lg.setColorAt(0.0, QColor(0, 217, 255, 45))
            lg.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(QPen(lg, 0.9))
            p.drawLine(QPointF(cx, floor_y + h * 0.02), QPointF(x_end, h))

        # Additive silky floor reflections: cyan core + subtle warm amber wing pools
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)
        for rx, ry, rxs, rys, col in [
            (0.50, 0.86, 0.30, 0.09, QColor(0, 217, 255, 105)),
            (0.50, 0.94, 0.24, 0.06, QColor(8, 123, 255, 95)),
            (0.16, 0.92, 0.18, 0.07, QColor(255, 168, 55, 68)),
            (0.84, 0.92, 0.18, 0.07, QColor(255, 168, 55, 68)),
            (0.32, 0.90, 0.12, 0.05, QColor(0, 217, 255, 58)),
            (0.68, 0.90, 0.12, 0.05, QColor(0, 217, 255, 58)),
        ]:
            rg = QRadialGradient(QPointF(w * rx, h * ry), w * rxs)
            rg.setColorAt(0.0, col)
            c0 = QColor(col)
            c0.setAlpha(0)
            rg.setColorAt(1.0, c0)
            p.setBrush(rg)
            p.drawEllipse(QPointF(w * rx, h * ry), w * rxs, h * rys)
        p.restore()

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 217, 255, 130), 1.0))
        p.drawRect(1, 1, int(w) - 2, int(h) - 2)
        p.end()
        return pix


class TacticalHudPanel(QFrame):
    """Crisp 1080p chamfered translucent navy glass HUD panel with silky cyan glow borders."""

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
        self._alert_state = "normal"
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
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 12 or h < 12:
            return

        chamfer = 14.0
        tilt = 12.0
        if self._angle_side == "left":
            poly = QPolygonF([
                QPointF(chamfer, 3.0),
                QPointF(w - 3.0, 3.0 + tilt),
                QPointF(w - 3.0, h - chamfer),
                QPointF(w - chamfer, h - 3.0),
                QPointF(3.0, h - 3.0 - tilt * 0.28),
                QPointF(3.0, chamfer),
            ])
        elif self._angle_side == "right":
            poly = QPolygonF([
                QPointF(3.0, 3.0 + tilt),
                QPointF(w - chamfer, 3.0),
                QPointF(w - 3.0, chamfer),
                QPointF(w - 3.0, h - 3.0 - tilt * 0.28),
                QPointF(chamfer, h - 3.0),
                QPointF(3.0, h - chamfer),
            ])
        else:
            poly = QPolygonF([
                QPointF(chamfer, 3.0),
                QPointF(w - chamfer, 3.0),
                QPointF(w - 3.0, chamfer),
                QPointF(w - 3.0, h - chamfer),
                QPointF(w - chamfer, h - 3.0),
                QPointF(chamfer, h - 3.0),
                QPointF(3.0, h - chamfer),
                QPointF(3.0, chamfer),
            ])

        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor(4, 17, 38, 214))
        bg.setColorAt(0.55, QColor(3, 11, 26, 204))
        bg.setColorAt(1.0, QColor(2, 8, 20, 222))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawPolygon(poly)

        if self._alert_state == "error":
            rim_primary, rim_secondary = QColor("#FF304F"), QColor("#FF6078")
        elif self._alert_state == "active":
            rim_primary, rim_secondary = QColor("#2CF4FF"), QColor("#087BFF")
        else:
            rim_primary, rim_secondary = QColor("#00D9FF"), QColor("#087BFF")

        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(rim_primary.red(), rim_primary.green(), rim_primary.blue(), 46), 4.8))
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(rim_secondary.red(), rim_secondary.green(), rim_secondary.blue(), 115), 1.6))
        p.drawPolygon(poly)

        bracket_c = QColor("#FF304F") if self._red_trim and self._alert_state == "active" else QColor("#8AF7FF")
        p.setPen(QPen(bracket_c, 2.2, Qt.SolidLine, Qt.RoundCap))
        if self._angle_side == "left":
            p.drawPolyline(QPolygonF([
                QPointF(3.0, chamfer + 22.0),
                QPointF(3.0, chamfer),
                QPointF(chamfer, 3.0),
                QPointF(w * 0.42, 3.0 + tilt * 0.40),
            ]))
            p.drawPolyline(QPolygonF([
                QPointF(w - chamfer - 20.0, h - 3.0),
                QPointF(w - chamfer, h - 3.0),
                QPointF(w - 3.0, h - chamfer),
            ]))
        elif self._angle_side == "right":
            p.drawPolyline(QPolygonF([
                QPointF(w * 0.58, 3.0 + tilt * 0.40),
                QPointF(w - chamfer, 3.0),
                QPointF(w - 3.0, chamfer),
                QPointF(w - 3.0, chamfer + 22.0),
            ]))
            p.drawPolyline(QPolygonF([
                QPointF(3.0, h - chamfer - 18.0),
                QPointF(3.0, h - chamfer),
                QPointF(chamfer + 18.0, h - 3.0),
            ]))
        p.restore()

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(210, 250, 255, 165), 0.9))
        p.drawPolygon(poly)


class TacticalCommandButton(QPushButton):
    """Reference-style crisp icon + uppercase tactical command shortcut button."""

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
        col = "#FF4D6A" if self._armed else "#00E5FF"
        self.setIcon(make_tactical_icon(self._icon_kind, col, 18))

    def _update_style(self) -> None:
        if self._armed:
            self.setStyleSheet(
                """
                QPushButton {
                    background-color: rgba(255, 48, 79, 0.24);
                    color: #FFFFFF;
                    border: 1px solid rgba(255, 48, 79, 0.85);
                    border-left: 3px solid #FF304F;
                    border-radius: 5px;
                    padding: 4px 10px;
                    text-align: left;
                    font-size: 11.5px;
                    font-weight: 700;
                    letter-spacing: 1.0px;
                }
                QPushButton:hover { background-color: rgba(255, 48, 79, 0.38); }
                """
            )
        else:
            self.setStyleSheet(
                """
                QPushButton {
                    background-color: rgba(6, 26, 54, 0.42);
                    color: #E8F8FF;
                    border: 1px solid rgba(0, 217, 255, 0.16);
                    border-left: 2px solid rgba(0, 217, 255, 0.65);
                    border-radius: 5px;
                    padding: 4px 10px;
                    text-align: left;
                    font-size: 11.5px;
                    font-weight: 700;
                    letter-spacing: 1.0px;
                }
                QPushButton:hover {
                    background-color: rgba(0, 217, 255, 0.22);
                    border: 1px solid #00E5FF;
                    border-left: 3px solid #FFFFFF;
                    color: #FFFFFF;
                }
                QPushButton:pressed { background-color: rgba(8, 123, 255, 0.36); }
                """
            )


class CyanTelemetryBar(QWidget):
    """Crisp horizontal neon bar matching SYSTEM STATUS in reference."""

    def __init__(self, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pct = 0.0
        self._label = label
        self.setMinimumHeight(23)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)

        self.name_lbl = QLabel(label)
        self.name_lbl.setFixedWidth(74)
        self.name_lbl.setStyleSheet(
            "color: #D2F4FF; font-size: 11px; font-weight: 700; letter-spacing: 0.9px; background: transparent;"
        )

        self.track = _GlowBarTrack(warn_high=(label != "NETWORK"))
        self.val_lbl = QLabel("0%")
        self.val_lbl.setFixedWidth(42)
        self.val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.val_lbl.setStyleSheet(
            "color: #FFFFFF; font-size: 11.5px; font-weight: 800; background: transparent;"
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
    """Razor-sharp HiDPI horizontal glowing neon bar."""

    def __init__(self, warn_high: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._val = 0.0
        self._warn_high = warn_high
        self.setFixedHeight(11)

    def set_value(self, val: float) -> None:
        if abs(val - self._val) >= 0.4:
            self._val = val
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        p.setPen(QPen(QColor(0, 217, 255, 65), 0.9))
        p.setBrush(QColor(6, 26, 56, 175))
        p.drawRoundedRect(QRectF(0, 1.5, w, h - 3.0), 2.5, 2.5)

        if self._val > 0.5:
            fw = max(6.0, (w - 2.0) * (self._val / 100.0))
            bar_r = QRectF(1.0, 2.0, fw, h - 4.0)
            p.setPen(Qt.NoPen)
            if self._warn_high and self._val >= 92.0:
                grad = QLinearGradient(0, 0, fw, 0)
                grad.setColorAt(0.0, QColor("#FF304F"))
                grad.setColorAt(1.0, QColor("#FF92A5"))
            else:
                grad = QLinearGradient(0, 0, fw, 0)
                grad.setColorAt(0.0, QColor("#087BFF"))
                grad.setColorAt(0.60, QColor("#00D9FF"))
                grad.setColorAt(1.0, QColor("#BDFCFF"))
            p.setBrush(grad)
            p.drawRoundedRect(bar_r, 2.0, 2.0)
            p.setBrush(QColor(255, 255, 255, 220))
            p.drawRoundedRect(QRectF(max(1.0, fw - 3.0), 2.3, 3.0, h - 4.6), 1.2, 1.2)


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
        border = "rgba(0, 245, 196, 0.65)" if self._online else "rgba(0, 217, 255, 0.45)"
        self.lbl.setStyleSheet(
            f"color: {col}; font-size: 10.5px; font-weight: 800; letter-spacing: 0.9px; background: transparent;"
        )
        self.setStyleSheet(
            f"QFrame {{ background-color: rgba(4, 15, 32, 0.80); border: 1px solid {border}; border-radius: 13px; }}"
        )
