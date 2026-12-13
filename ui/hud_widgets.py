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

        # Night skyscraper silhouettes + warm amber/cyan bokeh window columns framing Rocket
        if quality != "low":
            p.save()
            rng_city = random.Random(2026)
            # Distant tall obsidian towers flanking the center command window
            towers = [
                (0.00, 0.09, 0.00, 0.79, True),
                (0.08, 0.08, 0.06, 0.79, False),
                (0.15, 0.10, 0.01, 0.79, True),
                (0.24, 0.09, 0.11, 0.79, False),
                (0.32, 0.06, 0.20, 0.79, True),
                (0.62, 0.06, 0.20, 0.79, True),
                (0.67, 0.09, 0.10, 0.79, False),
                (0.75, 0.10, 0.01, 0.79, True),
                (0.84, 0.08, 0.06, 0.79, False),
                (0.91, 0.09, 0.00, 0.79, True),
            ]
            for px, pw, y0, y1, warm in towers:
                tx, tw, ty, th = w * px, w * pw, h * y0, h * (y1 - y0)
                tg = QLinearGradient(tx, ty, tx + tw, ty + th)
                tg.setColorAt(0.0, QColor(2, 8, 18, 200))
                tg.setColorAt(0.45, QColor(5, 18, 38, 175))
                tg.setColorAt(1.0, QColor(2, 7, 16, 220))
                p.setPen(Qt.NoPen)
                p.setBrush(tg)
                p.drawRect(QRectF(tx, ty, tw, th))

                # Subtle vertical architectural light rail
                beam = QLinearGradient(tx + tw * 0.22, ty, tx + tw * 0.22, ty + th)
                beam.setColorAt(0.0, QColor(0, 217, 255, 0))
                beam.setColorAt(0.45, QColor(255, 188, 86, 52) if warm else QColor(0, 217, 255, 58))
                beam.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(QPen(beam, 1.4))
                p.drawLine(QPointF(tx + tw * 0.22, ty), QPointF(tx + tw * 0.22, ty + th))

            # Out-of-focus cinematic city window lights & vertical bokeh orbs
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            p.setPen(Qt.NoPen)
            bokeh_count = 42 if quality == "balanced" else 64
            for _ in range(bokeh_count):
                side_left = rng_city.random() < 0.5
                bx = (rng_city.uniform(0.01, 0.34) if side_left else rng_city.uniform(0.66, 0.99)) * w
                by = rng_city.uniform(0.06, 0.74) * h
                br = rng_city.uniform(9.0, 26.0)
                col = (
                    QColor(255, 182, 70, rng_city.randint(24, 58))
                    if rng_city.random() < 0.62
                    else QColor(0, 220, 255, rng_city.randint(22, 52))
                )
                bg_orb = QRadialGradient(QPointF(bx, by), br)
                bg_orb.setColorAt(0.0, col)
                bg_orb.setColorAt(0.55, QColor(col.red(), col.green(), col.blue(), col.alpha() // 2))
                bg_orb.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setBrush(bg_orb)
                p.drawEllipse(QPointF(bx, by), br * 0.85, br * 1.15)
            p.restore()

        # Central subtle cyan atmospheric aura behind hologram Rocket (clean obsidian sky above)
        c_glow = QRadialGradient(QPointF(w * 0.50, h * 0.44), w * 0.36)
        c_glow.setColorAt(0.0, QColor(0, 217, 255, 108))
        c_glow.setColorAt(0.42, QColor(8, 123, 255, 44))
        c_glow.setColorAt(1.0, QColor(2, 8, 18, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(c_glow)
        p.drawRect(bounds)

        # Ceiling architectural perspective cyan rails
        for x0, x1, alpha in [(0.0, 0.28, 125), (1.0, 0.72, 125), (0.14, 0.36, 52), (0.86, 0.64, 52)]:
            g = QLinearGradient(w * x0, 0, w * x1, h * 0.14)
            g.setColorAt(0.0, QColor(0, 217, 255, alpha))
            g.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(QPen(g, 1.5))
            p.drawLine(QPointF(w * x0, 0), QPointF(w * x1, h * 0.14))

        # Smooth glossy obsidian metallic command deck floor
        floor_y = h * 0.77
        floor_g = QLinearGradient(0, floor_y, 0, h)
        floor_g.setColorAt(0.0, QColor(2, 10, 24, 0))
        floor_g.setColorAt(0.22, QColor(2, 10, 22, 232))
        floor_g.setColorAt(0.68, QColor(4, 15, 32, 248))
        floor_g.setColorAt(1.0, QColor(1, 3, 8, 255))
        p.setPen(Qt.NoPen)
        p.setBrush(floor_g)
        p.drawRect(QRectF(0, floor_y, w, h - floor_y))

        cx = w * 0.50
        for deg in range(-72, 76, 12):
            rad = math.radians(deg)
            x_end = cx + math.sin(rad) * w * 0.74
            lg = QLinearGradient(cx, floor_y + h * 0.02, x_end, h)
            lg.setColorAt(0.0, QColor(0, 217, 255, 48))
            lg.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(QPen(lg, 0.9))
            p.drawLine(QPointF(cx, floor_y + h * 0.02), QPointF(x_end, h))

        # Additive silky floor reflections: bright cyan centerpiece glow + warm amber wing floor reflections
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)
        for rx, ry, rxs, rys, col in [
            (0.50, 0.87, 0.30, 0.09, QColor(0, 225, 255, 130)),
            (0.50, 0.95, 0.25, 0.06, QColor(8, 135, 255, 110)),
            (0.16, 0.93, 0.16, 0.08, QColor(255, 172, 58, 118)),
            (0.84, 0.93, 0.16, 0.08, QColor(255, 172, 58, 118)),
            (0.16, 0.97, 0.09, 0.05, QColor(255, 215, 130, 75)),
            (0.84, 0.97, 0.09, 0.05, QColor(255, 215, 130, 75)),
            (0.32, 0.90, 0.11, 0.045, QColor(0, 217, 255, 72)),
            (0.68, 0.90, 0.11, 0.045, QColor(0, 217, 255, 72)),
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
        tilt_role: str = "mid",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._angle_side = angle_side
        self._red_trim = red_trim
        self._tilt_role = tilt_role
        self._alert_state = "normal"
        self.setAttribute(Qt.WA_TranslucentBackground)

    def set_tilt_role(self, role: str) -> None:
        if role != self._tilt_role:
            self._tilt_role = role
            self.update()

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
        # 3D perspective cockpit vanishing-point tilt matching the reference layout
        if self._tilt_role == "top":
            t_in, b_in = 18.0, 10.0
        elif self._tilt_role == "bot":
            t_in, b_in = 5.0, 16.0
        else:
            t_in, b_in = 8.0, 8.0

        if self._angle_side == "left":
            poly = QPolygonF([
                QPointF(chamfer, 3.0),
                QPointF(w - 3.0, 3.0 + t_in),
                QPointF(w - 3.0, h - chamfer - b_in * 0.4),
                QPointF(w - chamfer, h - 3.0 - b_in),
                QPointF(3.0, h - 3.0),
                QPointF(3.0, chamfer),
            ])
        elif self._angle_side == "right":
            poly = QPolygonF([
                QPointF(3.0, 3.0 + t_in),
                QPointF(w - chamfer, 3.0),
                QPointF(w - 3.0, chamfer),
                QPointF(w - 3.0, h - 3.0),
                QPointF(chamfer, h - 3.0 - b_in),
                QPointF(3.0, h - chamfer - b_in * 0.4),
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
        bg.setColorAt(0.0, QColor(4, 19, 44, 208))
        bg.setColorAt(0.55, QColor(3, 12, 30, 196))
        bg.setColorAt(1.0, QColor(2, 8, 22, 218))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawPolygon(poly)

        if self._alert_state == "error":
            rim_primary, rim_secondary = QColor("#FF304F"), QColor("#FF6078")
        elif self._alert_state == "active":
            rim_primary, rim_secondary = QColor("#45F6FF"), QColor("#087BFF")
        else:
            rim_primary, rim_secondary = QColor("#00D9FF"), QColor("#087BFF")

        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(rim_primary.red(), rim_primary.green(), rim_primary.blue(), 62), 5.6))
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(rim_secondary.red(), rim_secondary.green(), rim_secondary.blue(), 135), 1.8))
        p.drawPolygon(poly)

        # Signature glowing cyan corner accent bevel bars from the reference panels
        bracket_c = QColor("#FF304F") if self._red_trim and self._alert_state == "active" else QColor("#B4FAFF")
        p.setPen(QPen(QColor(0, 232, 255, 130), 6.0, Qt.SolidLine, Qt.RoundCap))
        if self._angle_side == "left":
            top_bar = QPolygonF([
                QPointF(3.0, chamfer + 24.0),
                QPointF(3.0, chamfer),
                QPointF(chamfer, 3.0),
                QPointF(w * 0.48, 3.0 + t_in * 0.46),
            ])
            bot_bar = QPolygonF([
                QPointF(w * 0.46, h - 3.0 - b_in * 0.54),
                QPointF(w - chamfer, h - 3.0 - b_in),
                QPointF(w - 3.0, h - chamfer - b_in * 0.4),
            ])
            p.drawPolyline(top_bar)
            p.drawPolyline(bot_bar)
            p.setPen(QPen(bracket_c, 2.5, Qt.SolidLine, Qt.RoundCap))
            p.drawPolyline(top_bar)
            p.drawPolyline(bot_bar)
        elif self._angle_side == "right":
            top_bar = QPolygonF([
                QPointF(w * 0.52, 3.0 + t_in * 0.46),
                QPointF(w - chamfer, 3.0),
                QPointF(w - 3.0, chamfer),
                QPointF(w - 3.0, chamfer + 24.0),
            ])
            bot_bar = QPolygonF([
                QPointF(3.0, h - chamfer - b_in * 0.4),
                QPointF(chamfer, h - 3.0 - b_in),
                QPointF(w * 0.54, h - 3.0 - b_in * 0.54),
            ])
            p.drawPolyline(top_bar)
            p.drawPolyline(bot_bar)
            p.setPen(QPen(bracket_c, 2.5, Qt.SolidLine, Qt.RoundCap))
            p.drawPolyline(top_bar)
            p.drawPolyline(bot_bar)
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
