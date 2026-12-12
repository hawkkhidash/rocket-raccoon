"""High-contrast angled floating cyber-HUD frames, hex status badge, capsule bars, and vector icons."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt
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
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QWidget


class GoatSidebarFrame(QFrame):
    """Exact floating left HUD wing matching double-rail notched perspective and crimson/cyan neon glow."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = float(self.width())
        h = float(self.height())
        m = 7.0
        tilt = 15.0  # Left edge taller, right edge tapered inward toward Rocket
        cut_l = 15.0
        cut_r = 12.0

        # Inner main glass polygon with exact top/bottom perspective & notch
        poly = QPolygonF(
            [
                QPointF(m + cut_l, m),
                QPointF(w * 0.43, m + 5.0),
                QPointF(w * 0.49, m + 1.0),
                QPointF(w * 0.72, m + 6.5),
                QPointF(w - m - cut_r, m + tilt),
                QPointF(w - m, m + tilt + cut_r),
                QPointF(w - m, h - m - tilt - cut_r),
                QPointF(w - m - cut_r, h - m - tilt),
                QPointF(w * 0.66, h - m - tilt * 0.6),
                QPointF(w * 0.58, h - m - 2.0),
                QPointF(w * 0.44, h - m - 5.0),
                QPointF(m + cut_l, h - m),
                QPointF(m, h - m - cut_l),
                QPointF(m, m + cut_l),
            ]
        )

        # Deep obsidian glass interior
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(3, 6, 14, 228))
        p.drawPolygon(poly)

        # Dual neon border gradient (cyan corners + crimson accents)
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor("#00F0FF"))
        grad.setColorAt(0.32, QColor("#FF2038"))
        grad.setColorAt(0.55, QColor("#00D8FF"))
        grad.setColorAt(0.80, QColor("#FF1834"))
        grad.setColorAt(1.0, QColor("#00F0FF"))

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 240, 255, 48), 6.0))
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(255, 24, 52, 42), 5.0))
        p.drawPolygon(poly)
        p.setPen(QPen(grad, 1.6))
        p.drawPolygon(poly)

        # Outer detached double-rail tech brackets (exact crimson & cyan edge rails!)
        # 1. Top-left cyan rail
        p.setPen(QPen(QColor("#00F0FF"), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(m - 3.5, m + cut_l + 24),
                    QPointF(m - 3.5, m + cut_l - 1),
                    QPointF(m + cut_l - 1, m - 3.5),
                    QPointF(w * 0.36, m + 0.5),
                ]
            )
        )
        # 2. Top-center bright crimson rail segment
        p.setPen(QPen(QColor(255, 28, 52, 110), 6.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(w * 0.44, m - 2.5), QPointF(w * 0.68, m + 3.0))
        p.setPen(QPen(QColor("#FF3850"), 2.4, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(w * 0.44, m - 2.5), QPointF(w * 0.68, m + 3.0))

        # 3. Left-side mid crimson accent rails
        p.setPen(QPen(QColor(255, 24, 48, 120), 6.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(m - 3.5, h * 0.24), QPointF(m - 3.5, h * 0.40))
        p.drawLine(QPointF(m - 3.5, h * 0.62), QPointF(m - 3.5, h * 0.78))
        p.setPen(QPen(QColor("#FF2842"), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(m - 3.5, h * 0.24), QPointF(m - 3.5, h * 0.40))
        p.drawLine(QPointF(m - 3.5, h * 0.62), QPointF(m - 3.5, h * 0.78))

        # 4. Right-side mid crimson glow rail
        p.setPen(QPen(QColor(255, 24, 48, 120), 6.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(w - m + 3.5, h * 0.34), QPointF(w - m + 3.5, h * 0.54))
        p.setPen(QPen(QColor("#FF2842"), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(w - m + 3.5, h * 0.34), QPointF(w - m + 3.5, h * 0.54))

        # 5. Bottom-left cyan corner rail
        p.setPen(QPen(QColor("#00F0FF"), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(m - 3.5, h - m - cut_l - 22),
                    QPointF(m - 3.5, h - m - cut_l + 1),
                    QPointF(m + cut_l - 1, h - m + 3.5),
                    QPointF(w * 0.32, h - m + 0.5),
                ]
            )
        )
        # 6. Bottom-right crimson corner rail
        p.setPen(QPen(QColor(255, 24, 48, 120), 6.0, Qt.SolidLine, Qt.RoundCap))
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(w * 0.54, h - m + 0.5),
                    QPointF(w - m - cut_r + 1, h - m - tilt + 3.5),
                    QPointF(w - m + 3.5, h - m - tilt - cut_r + 1),
                    QPointF(w - m + 3.5, h * 0.74),
                ]
            )
        )
        p.setPen(QPen(QColor("#FF2E48"), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(w * 0.54, h - m + 0.5),
                    QPointF(w - m - cut_r + 1, h - m - tilt + 3.5),
                    QPointF(w - m + 3.5, h - m - tilt - cut_r + 1),
                    QPointF(w - m + 3.5, h * 0.74),
                ]
            )
        )


class GoatNavButton(QPushButton):
    """Sidebar navigation button matching exact chamfered cyan-to-crimson active pill and fading Roast row."""

    def __init__(
        self,
        label: str,
        icon_kind: str,
        is_roast: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(label, parent)
        self._icon_kind = icon_kind
        self._is_roast = is_roast
        self._hovered = False
        self.setFixedHeight(44)
        self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        is_active = str(self.property("active")).lower() == "true"

        cut = 9.0
        m = 2.0
        poly = QPolygonF(
            [
                QPointF(m + cut, m),
                QPointF(w - m - cut, m),
                QPointF(w - m, m + cut),
                QPointF(w - m, h - m - cut),
                QPointF(w - m - cut, h - m),
                QPointF(m + cut, h - m),
                QPointF(m, h - m - cut),
                QPointF(m, m + cut),
            ]
        )

        if is_active and self._is_roast:
            # Engaged Roast Mode: fiery red active highlight
            fill_grad = QLinearGradient(0, 0, w, 0)
            fill_grad.setColorAt(0.0, QColor(255, 24, 52, 165))
            fill_grad.setColorAt(0.55, QColor(180, 12, 34, 185))
            fill_grad.setColorAt(1.0, QColor(255, 16, 40, 210))
            p.setPen(Qt.NoPen)
            p.setBrush(fill_grad)
            p.drawPolygon(poly)

            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 42, 72, 95), 5.0))
            p.drawPolygon(poly)
            p.setPen(QPen(QColor("#FF203C"), 2.0))
            p.drawPolygon(poly)
        elif is_active:
            # Exact horizontal cyan-left to crimson-right gradient capsule fill + border!
            fill_grad = QLinearGradient(0, 0, w, 0)
            fill_grad.setColorAt(0.0, QColor(0, 210, 255, 78))
            fill_grad.setColorAt(0.45, QColor(12, 22, 42, 165))
            fill_grad.setColorAt(1.0, QColor(255, 22, 48, 175))
            p.setPen(Qt.NoPen)
            p.setBrush(fill_grad)
            p.drawPolygon(poly)

            border_grad = QLinearGradient(0, 0, w, 0)
            border_grad.setColorAt(0.0, QColor("#00F2FF"))
            border_grad.setColorAt(0.42, QColor("#A0F6FF"))
            border_grad.setColorAt(0.70, QColor("#FF4D66"))
            border_grad.setColorAt(1.0, QColor("#FF1834"))

            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 240, 255, 60), 5.0))
            p.drawPolygon(poly)
            p.setPen(QPen(border_grad, 1.9))
            p.drawPolygon(poly)
        elif self._is_roast:
            # Default unpressed Roast button: cool electric blue fading border
            fill_grad = QLinearGradient(0, 0, w, h)
            fill_grad.setColorAt(0.0, QColor(0, 195, 255, 48 if self._hovered else 24))
            fill_grad.setColorAt(0.75, QColor(0, 145, 255, 62 if self._hovered else 34))
            fill_grad.setColorAt(1.0, QColor(0, 145, 255, 8))
            p.setPen(Qt.NoPen)
            p.setBrush(fill_grad)
            p.drawPolygon(poly)

            border_grad = QLinearGradient(0, 0, w, 0)
            border_grad.setColorAt(0.0, QColor(0, 235, 255, 195 if self._hovered else 130))
            border_grad.setColorAt(0.65, QColor(0, 180, 255, 130 if self._hovered else 72))
            border_grad.setColorAt(1.0, QColor(0, 180, 255, 12))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(border_grad, 1.4))
            p.drawPolygon(poly)
        elif self._hovered:
            p.setPen(QPen(QColor(0, 229, 255, 110), 1.2))
            p.setBrush(QColor(0, 229, 255, 24))
            p.drawPolygon(poly)

        # Draw crisp icon on the left (blue by default for Roast; red when Roast is active/pressed)
        if self._is_roast:
            icon_col = "#FF3A4E" if is_active else "#00F0FF"
        else:
            icon_col = "#00F0FF"
        ico = make_hud_icon(self._icon_kind, icon_col, 24)
        pm = ico.pixmap(24, 24)
        p.drawPixmap(16, int((h - 24) / 2), pm)

        # Draw crisp label
        p.setPen(QColor("#FFFFFF") if (is_active or self._hovered or self._is_roast) else QColor("#E2ECF8"))
        font = QFont("Segoe UI", 11, QFont.Bold if is_active else QFont.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(52, 0, w - 62, h), Qt.AlignVCenter | Qt.AlignLeft, self.text().strip())


class GoatCardFrame(QFrame):
    """Right-hand angled cockpit HUD panel with deep chamfered corners & high-contrast neon glow."""

    def __init__(self, parent: QWidget | None = None, bottom_crimson: bool = True) -> None:
        super().__init__(parent)
        self._bottom_crimson = bottom_crimson
        self.setAttribute(Qt.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = float(self.width())
        h = float(self.height())
        m = 3.5
        cut_tl = 18.0
        cut_br = 15.0
        cut_sm = 7.0

        poly = QPolygonF(
            [
                QPointF(m + cut_tl, m + 3.0),
                QPointF(w - m - cut_sm, m),
                QPointF(w - m, m + cut_sm),
                QPointF(w - m, h - m - cut_br),
                QPointF(w - m - cut_br, h - m),
                QPointF(m + cut_sm, h - m - 3.0),
                QPointF(m, h - m - cut_sm - 3.0),
                QPointF(m, m + cut_tl + 3.0),
            ]
        )

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(3, 7, 16, 230))
        p.drawPolygon(poly)

        grad = QLinearGradient(0, 0, w, h)
        if self._bottom_crimson:
            grad.setColorAt(0.0, QColor("#00F0FF"))
            grad.setColorAt(0.45, QColor("#00C8FF"))
            grad.setColorAt(0.72, QColor("#FF1430"))
            grad.setColorAt(1.0, QColor("#FF2E48"))
        else:
            grad.setColorAt(0.0, QColor("#00F0FF"))
            grad.setColorAt(0.70, QColor("#00D8FF"))
            grad.setColorAt(1.0, QColor("#FF1E3C"))

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 240, 255, 48), 6.0))
        p.drawPolygon(poly)
        p.setPen(QPen(grad, 1.9))
        p.drawPolygon(poly)

        # Subtle glass top highlight reflection (GPU-light gradient)
        glass_hi = QLinearGradient(0, m, 0, h * 0.42)
        glass_hi.setColorAt(0.0, QColor(140, 235, 255, 24))
        glass_hi.setColorAt(1.0, QColor(140, 235, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glass_hi)
        p.drawPolygon(poly)

        # Bright laser corner accents
        p.setPen(QPen(QColor(210, 252, 255, 230), 2.1))
        p.drawLine(QPointF(m, m + cut_tl + 3.0), QPointF(m + cut_tl, m + 3.0))
        p.drawLine(QPointF(m + cut_tl, m + 3.0), QPointF(m + cut_tl + 34, m + 2.2))
        p.setPen(QPen(QColor(255, 80, 102, 235), 2.2))
        p.drawLine(QPointF(w - m - cut_br - 32, h - m - 0.5), QPointF(w - m - cut_br, h - m))


class HexOnlineBadge(QLabel):
    """Top-center hexagonal chamfered status pill ('● ONLINE' / '● API ERROR' / '● OFFLINE')."""

    def __init__(self, text: str = "● OFFLINE", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._online = False
        self.setFixedSize(198, 28)
        self.setAlignment(Qt.AlignCenter)

    def set_online_state(self, text: str, is_online: bool) -> None:
        self._online = is_online
        self.setText(text)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cut = 11.0
        m = 1.5

        hex_poly = QPolygonF(
            [
                QPointF(m + cut, m),
                QPointF(w - m - cut, m),
                QPointF(w - m, h / 2.0),
                QPointF(w - m - cut, h - m),
                QPointF(m + cut, h - m),
                QPointF(m, h / 2.0),
            ]
        )

        fill = QColor(8, 28, 22, 235) if self._online else QColor(36, 10, 16, 235)
        border = QColor(46, 240, 160, 245) if self._online else QColor(255, 168, 38, 235)
        dot_col = QColor("#2EE59D") if self._online else QColor("#FFB020")
        txt_col = QColor("#E2FFF4") if self._online else QColor("#FFE3B0")

        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPolygon(hex_poly)

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(border, 1.6))
        p.drawPolygon(hex_poly)

        label = self.text().lstrip("● ").strip()
        font = QFont("Segoe UI", 9, QFont.Bold)
        font.setLetterSpacing(QFont.AbsoluteSpacing, 1.2)
        p.setFont(font)

        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(label)
        total_w = 12 + tw
        start_x = (w - total_w) / 2.0

        p.setPen(Qt.NoPen)
        p.setBrush(dot_col)
        p.drawEllipse(QPointF(start_x + 4, h / 2.0), 3.8, 3.8)

        p.setPen(txt_col)
        p.drawText(QRectF(start_x + 12, 0, tw + 4, h), Qt.AlignVCenter | Qt.AlignLeft, label)


class GoatWindowControlsFrame(QFrame):
    """Top-right chamfered cyan-framed HUD window controls container."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        m = 1.5
        cut = 9.0
        poly = QPolygonF(
            [
                QPointF(m + cut, m),
                QPointF(w - m, m),
                QPointF(w - m, h - m - cut),
                QPointF(w - m - cut, h - m),
                QPointF(m, h - m),
                QPointF(m, m + cut),
            ]
        )
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(4, 9, 20, 230))
        p.drawPolygon(poly)

        grad = QLinearGradient(0, 0, w, 0)
        grad.setColorAt(0.0, QColor("#00F0FF"))
        grad.setColorAt(0.75, QColor("#00D4FF"))
        grad.setColorAt(1.0, QColor("#FF2038"))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(grad, 1.6))
        p.drawPolygon(poly)


class GoatInputPillFrame(QFrame):
    """Bottom floating crimson-and-cyan neon stadium pill integrated into the holographic floor."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._state = "Idle"
        self._quality = "balanced"

    def set_visual_state(self, state: str, quality: str = "balanced") -> None:
        norm_q = quality if quality in ("low", "balanced", "high") else "balanced"
        if state != self._state or norm_q != self._quality:
            self._state = state
            self._quality = norm_q
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        r = (h - 6.0) / 2.0
        rect = QRectF(3.0, 3.0, w - 6.0, h - 6.0)

        p.setPen(Qt.NoPen)
        # Floor reflection sheen directly underneath & around pill ends
        if self._quality != "low":
            left_glow_col = QColor(0, 229, 255, 115 if self._state == "Listening" else 55)
            lg = QLinearGradient(0, 0, w, 0)
            lg.setColorAt(0.0, left_glow_col)
            lg.setColorAt(0.28, QColor(0, 180, 255, 24))
            lg.setColorAt(0.72, QColor(255, 24, 52, 24))
            lg.setColorAt(1.0, QColor(255, 32, 62, 65))
            p.setBrush(lg)
            p.drawRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), r + 2, r + 2)

        p.setBrush(QColor(4, 7, 16, 242))
        p.drawRoundedRect(rect, r, r)

        # Dual metallic top reflection inside pill
        if self._quality == "high":
            top_sheen = QLinearGradient(0, rect.top(), 0, rect.center().y())
            top_sheen.setColorAt(0.0, QColor(255, 255, 255, 22))
            top_sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setBrush(top_sheen)
            p.drawRoundedRect(rect, r, r)

        # State-responsive dual-color neon perimeter
        p.setBrush(Qt.NoBrush)
        if self._state == "Listening":
            bloom_col = QColor(0, 225, 255, 110)
            c0, c1, c2 = "#00F2FF", "#7BF4FF", "#FF2444"
            # Blue ring around mic capsule end
            p.setPen(QPen(QColor(0, 235, 255, 165), 2.2))
            p.drawEllipse(QPointF(29.0, h / 2.0), 21.5, 21.5)
        elif self._state == "Executing":
            bloom_col = QColor(0, 235, 255, 100)
            c0, c1, c2 = "#00F2FF", "#FFFFFF", "#FF2040"
        elif self._state == "Error":
            bloom_col = QColor(255, 36, 48, 120)
            c0, c1, c2 = "#FF2038", "#FF9040", "#FF2038"
        elif self._state == "Thinking":
            bloom_col = QColor(120, 110, 255, 80)
            c0, c1, c2 = "#00E5FF", "#B86BFF", "#FF2848"
        else:
            bloom_col = QColor(255, 18, 44, 75)
            c0, c1, c2 = "#00E5FF", "#FF6B84", "#FF1E38"

        if self._quality != "low":
            p.setPen(QPen(bloom_col, 7.5))
            p.drawRoundedRect(rect, r, r)

        grad = QLinearGradient(0, 0, w, 0)
        grad.setColorAt(0.0, QColor(c0))
        grad.setColorAt(0.42, QColor(c1))
        grad.setColorAt(1.0, QColor(c2))
        p.setPen(QPen(grad, 2.0))
        p.drawRoundedRect(rect, r, r)


class GlowingCapsuleBar(QWidget):
    """High-contrast crimson-red glowing capsule progress bar for SYSTEM STATUS."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = 0
        self.setFixedHeight(12)

    def setValue(self, val: int) -> None:  # noqa: N802
        clamped = max(0, min(100, int(val)))
        if clamped != self._value:
            self._value = clamped
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        track_rect = QRectF(1.0, 2.0, w - 2.0, h - 4.0)
        r = track_rect.height() / 2.0

        p.setPen(QPen(QColor(255, 30, 56, 110), 1.0))
        p.setBrush(QColor(14, 8, 16, 235))
        p.drawRoundedRect(track_rect, r, r)

        if self._value > 0:
            fill_w = max(track_rect.height(), track_rect.width() * (self._value / 100.0))
            fill_rect = QRectF(track_rect.left(), track_rect.top(), fill_w, track_rect.height())
            grad = QLinearGradient(fill_rect.left(), 0, fill_rect.right(), 0)
            grad.setColorAt(0.0, QColor("#B00920"))
            grad.setColorAt(0.68, QColor("#FF1834"))
            grad.setColorAt(1.0, QColor("#FF687A"))
            p.setPen(Qt.NoPen)
            p.setBrush(grad)
            p.drawRoundedRect(fill_rect, r, r)


def make_hud_icon(kind: str, color_hex: str = "#00F0FF", size: int = 24) -> QIcon:
    """Render crisp vector cyber-HUD icons cleanly without relying on font glyphs."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    c = QColor(color_hex)
    pen = QPen(c, max(1.6, size * 0.08), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    s = float(size)

    if kind == "home_badge":
        p.setPen(QPen(QColor("#00F0FF"), 1.7))
        p.setBrush(QColor(0, 240, 255, 48))
        p.drawRoundedRect(QRectF(1.5, 1.5, s - 3.0, s - 3.0), 6, 6)
        p.setPen(QPen(QColor("#FFFFFF"), max(1.7, s * 0.08), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        roof = QPolygonF([QPointF(s * 0.22, s * 0.50), QPointF(s * 0.50, s * 0.24), QPointF(s * 0.78, s * 0.50)])
        p.drawPolyline(roof)
        p.drawRect(QRectF(s * 0.30, s * 0.48, s * 0.40, s * 0.30))
    elif kind == "home":
        roof = QPolygonF([QPointF(s * 0.16, s * 0.48), QPointF(s * 0.50, s * 0.18), QPointF(s * 0.84, s * 0.48)])
        p.drawPolyline(roof)
        p.drawRect(QRectF(s * 0.25, s * 0.46, s * 0.50, s * 0.36))
        p.drawRect(QRectF(s * 0.43, s * 0.60, s * 0.14, s * 0.22))
    elif kind == "commands":
        p.drawRoundedRect(QRectF(s * 0.15, s * 0.20, s * 0.70, s * 0.60), 3, 3)
        p.drawPolyline(QPolygonF([QPointF(s * 0.28, s * 0.38), QPointF(s * 0.44, s * 0.50), QPointF(s * 0.28, s * 0.62)]))
        p.drawLine(QPointF(s * 0.50, s * 0.62), QPointF(s * 0.70, s * 0.62))
    elif kind == "files":
        folder = QPolygonF(
            [
                QPointF(s * 0.15, s * 0.28),
                QPointF(s * 0.40, s * 0.28),
                QPointF(s * 0.48, s * 0.36),
                QPointF(s * 0.85, s * 0.36),
                QPointF(s * 0.85, s * 0.76),
                QPointF(s * 0.15, s * 0.76),
            ]
        )
        p.drawPolygon(folder)
    elif kind == "apps":
        for rx, ry in [(0.18, 0.18), (0.55, 0.18), (0.18, 0.55), (0.55, 0.55)]:
            p.drawRoundedRect(QRectF(s * rx, s * ry, s * 0.27, s * 0.27), 2, 2)
    elif kind == "system":
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.16, s * 0.16)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.30, s * 0.30)
        for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7)]:
            p.drawLine(
                QPointF(s * (0.50 + dx * 0.29), s * (0.50 + dy * 0.29)),
                QPointF(s * (0.50 + dx * 0.38), s * (0.50 + dy * 0.38)),
            )
    elif kind == "settings":
        for y, knob_x in [(0.28, 0.36), (0.50, 0.66), (0.72, 0.44)]:
            p.drawLine(QPointF(s * 0.16, s * y), QPointF(s * 0.84, s * y))
            p.setBrush(QColor("#040812"))
            p.drawEllipse(QPointF(s * knob_x, s * y), s * 0.08, s * 0.08)
            p.setBrush(Qt.NoBrush)
    elif kind == "roast":
        # Glowing flame outline using active theme color (blue by default, red when pressed)
        c = QColor(color_hex)
        fill_c = QColor(c)
        fill_c.setAlpha(42)
        p.setPen(QPen(c, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(fill_c)
        flame = QPainterPath()
        flame.moveTo(s * 0.50, s * 0.14)
        flame.cubicTo(s * 0.80, s * 0.40, s * 0.82, s * 0.72, s * 0.50, s * 0.86)
        flame.cubicTo(s * 0.18, s * 0.72, s * 0.24, s * 0.44, s * 0.44, s * 0.34)
        flame.cubicTo(s * 0.42, s * 0.48, s * 0.54, s * 0.48, s * 0.50, s * 0.14)
        p.drawPath(flame)
        inner = QPainterPath()
        inner.moveTo(s * 0.50, s * 0.46)
        inner.cubicTo(s * 0.62, s * 0.58, s * 0.62, s * 0.74, s * 0.50, s * 0.80)
        inner.cubicTo(s * 0.38, s * 0.74, s * 0.40, s * 0.58, s * 0.50, s * 0.46)
        p.drawPath(inner)
    elif kind == "mic":
        p.drawRoundedRect(QRectF(s * 0.37, s * 0.16, s * 0.26, s * 0.42), s * 0.13, s * 0.13)
        p.drawArc(QRectF(s * 0.26, s * 0.30, s * 0.48, s * 0.40), 180 * 16, 180 * 16)
        p.drawLine(QPointF(s * 0.50, s * 0.70), QPointF(s * 0.50, s * 0.84))
        p.drawLine(QPointF(s * 0.36, s * 0.84), QPointF(s * 0.64, s * 0.84))
    elif kind == "send":
        plane = QPolygonF(
            [
                QPointF(s * 0.16, s * 0.50),
                QPointF(s * 0.84, s * 0.20),
                QPointF(s * 0.62, s * 0.84),
                QPointF(s * 0.46, s * 0.58),
            ]
        )
        p.drawPolygon(plane)
        p.drawLine(QPointF(s * 0.46, s * 0.58), QPointF(s * 0.84, s * 0.20))
    elif kind == "play":
        tri = QPolygonF([QPointF(s * 0.30, s * 0.20), QPointF(s * 0.80, s * 0.50), QPointF(s * 0.30, s * 0.80)])
        p.drawPolygon(tri)
    elif kind == "gamepad":
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.32, s * 0.72, s * 0.40), 7, 7)
        p.drawLine(QPointF(s * 0.26, s * 0.52), QPointF(s * 0.40, s * 0.52))
        p.drawLine(QPointF(s * 0.33, s * 0.45), QPointF(s * 0.33, s * 0.59))
        p.drawEllipse(QPointF(s * 0.66, s * 0.47), s * 0.04, s * 0.04)
        p.drawEllipse(QPointF(s * 0.72, s * 0.56), s * 0.04, s * 0.04)
    elif kind == "capture":
        for x0, y0, dx, dy in [
            (0.18, 0.18, 0.18, 0.18),
            (0.82, 0.18, -0.18, 0.18),
            (0.18, 0.82, 0.18, -0.18),
            (0.82, 0.82, -0.18, -0.18),
        ]:
            p.drawLine(QPointF(s * x0, s * y0), QPointF(s * (x0 + dx), s * y0))
            p.drawLine(QPointF(s * x0, s * y0), QPointF(s * x0, s * (y0 + dy)))
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.12, s * 0.12)
    elif kind == "cpu":
        p.drawRect(QRectF(s * 0.26, s * 0.26, s * 0.48, s * 0.48))
        p.drawRect(QRectF(s * 0.38, s * 0.38, s * 0.24, s * 0.24))
        for t in (0.36, 0.50, 0.64):
            p.drawLine(QPointF(s * t, s * 0.14), QPointF(s * t, s * 0.26))
            p.drawLine(QPointF(s * t, s * 0.74), QPointF(s * t, s * 0.86))
            p.drawLine(QPointF(s * 0.14, s * t), QPointF(s * 0.26, s * t))
            p.drawLine(QPointF(s * 0.74, s * t), QPointF(s * 0.86, s * t))
    elif kind == "ram":
        p.drawRect(QRectF(s * 0.16, s * 0.30, s * 0.68, s * 0.40))
        for x in (0.28, 0.44, 0.60):
            p.drawRect(QRectF(s * x, s * 0.38, s * 0.10, s * 0.22))
    elif kind == "gpu":
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.28, s * 0.72, s * 0.44), 3, 3)
        p.drawEllipse(QPointF(s * 0.42, s * 0.50), s * 0.12, s * 0.12)
        p.drawEllipse(QPointF(s * 0.68, s * 0.50), s * 0.08, s * 0.08)
    elif kind == "weather":
        p.drawArc(QRectF(s * 0.48, s * 0.16, s * 0.30, s * 0.30), -40 * 16, 250 * 16)
        p.drawRoundedRect(QRectF(s * 0.18, s * 0.44, s * 0.58, s * 0.32), 7, 7)

    p.end()
    return QIcon(pm)


class RocketVisionButton(QPushButton):
    """Futuristic circular neon eye/camera button with 5 states: OFF, ACTIVATING, ACTIVE, PAUSED, ERROR."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self._vision_state = "OFF"
        self._hovered = False
        self._phase = 0.0
        self.setFixedSize(42, 40)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("RocketVisionButton")
        self.setToolTip("Rocket Vision (Off) — Click to share screen")

        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._tick_anim)

    @property
    def vision_state(self) -> str:
        return self._vision_state

    def set_vision_state(self, state: str, detail: str = "") -> None:
        norm = (state or "OFF").upper()
        if norm not in ("OFF", "ACTIVATING", "ACTIVE", "PAUSED", "ERROR"):
            norm = "OFF"
        self._vision_state = norm
        if norm == "ACTIVATING":
            self.setToolTip("Rocket Vision — Scanning & requesting screen feed...")
            if not self._anim_timer.isActive():
                self._anim_timer.start(45)
        elif norm == "ACTIVE":
            self.setToolTip(detail or "Rocket Vision LIVE — Click to stop sharing immediately")
            if not self._anim_timer.isActive():
                self._anim_timer.start(70)
        elif norm == "PAUSED":
            self.setToolTip(detail or "Rocket Vision PAUSED — Click to stop or use HUD bar to resume")
            self._anim_timer.stop()
        elif norm == "ERROR":
            self.setToolTip(f"Rocket Vision Error: {detail}" if detail else "Rocket Vision Error — Click to retry")
            self._anim_timer.stop()
        else:
            self.setToolTip("Rocket Vision (Off) — Click to share screen with Rocket")
            self._anim_timer.stop()
        self.update()

    def _tick_anim(self) -> None:
        self._phase = (self._phase + 0.14) % 6.283185
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._anim_timer.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._vision_state in ("ACTIVATING", "ACTIVE") and not self._anim_timer.isActive():
            self._anim_timer.start(45 if self._vision_state == "ACTIVATING" else 70)

    def paintEvent(self, event) -> None:  # noqa: N802
        import math

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        rad = min(w, h) / 2.0 - 3.0
        st = self._vision_state

        pulse = 0.5 + 0.5 * math.sin(self._phase * 2.0)

        # 1. Subtle outer glow halo
        if st == "ACTIVE":
            halo = QRadialGradient(QPointF(cx, cy), rad + 5.0)
            halo.setColorAt(0.4, QColor(255, 36, 60, int(75 + 45 * pulse)))
            halo.setColorAt(0.8, QColor(0, 229, 255, int(60 + 35 * pulse)))
            halo.setColorAt(1.0, QColor(0, 229, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(cx, cy), rad + 4.5, rad + 4.5)
        elif st == "ACTIVATING" or self._hovered:
            halo = QRadialGradient(QPointF(cx, cy), rad + 4.0)
            halo.setColorAt(0.45, QColor(0, 229, 255, 75))
            halo.setColorAt(1.0, QColor(0, 229, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(cx, cy), rad + 4.0, rad + 4.0)

        # 2. Circular dark futuristic body
        if st == "PAUSED":
            fill_col = QColor(12, 18, 30, 175)
        elif st == "ACTIVE":
            fill_col = QColor(16, 12, 28, 240)
        elif st == "ERROR":
            fill_col = QColor(34, 10, 16, 235)
        else:
            fill_col = QColor(6, 12, 24, 235) if not self._hovered else QColor(10, 22, 42, 245)

        p.setPen(Qt.NoPen)
        p.setBrush(fill_col)
        p.drawEllipse(QPointF(cx, cy), rad, rad)

        # 3. Neon blue & red outline
        p.setBrush(Qt.NoBrush)
        if st == "ACTIVE":
            border_grad = QLinearGradient(0, 0, w, h)
            border_grad.setColorAt(0.0, QColor("#FF243C"))
            border_grad.setColorAt(0.5, QColor("#FF4D6D"))
            border_grad.setColorAt(1.0, QColor("#00E5FF"))
            p.setPen(QPen(border_grad, 2.2))
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        elif st == "ACTIVATING":
            p.setPen(QPen(QColor(0, 229, 255, 95), 1.6))
            p.drawEllipse(QPointF(cx, cy), rad, rad)
            arc_rect = QRectF(cx - rad, cy - rad, rad * 2.0, rad * 2.0)
            start_deg = int((self._phase / 6.283185) * 360.0)
            p.setPen(QPen(QColor("#00F2FF"), 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc_rect, start_deg * 16, 110 * 16)
            p.setPen(QPen(QColor("#FF2846"), 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc_rect, (start_deg + 180) * 16, 85 * 16)
        elif st == "PAUSED":
            p.setPen(QPen(QColor(95, 130, 165, 145), 1.5))
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        elif st == "ERROR":
            p.setPen(QPen(QColor("#FF2A4B"), 2.0))
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        else:
            border_grad = QLinearGradient(0, 0, w, h)
            border_grad.setColorAt(0.0, QColor(0, 229, 255, 220 if self._hovered else 155))
            border_grad.setColorAt(0.75, QColor(0, 165, 255, 200 if self._hovered else 135))
            border_grad.setColorAt(1.0, QColor(255, 42, 75, 200 if self._hovered else 120))
            p.setPen(QPen(border_grad, 1.8 if self._hovered else 1.5))
            p.drawEllipse(QPointF(cx, cy), rad, rad)

        # 4. Futuristic Eye / Camera Lens Icon
        if st == "PAUSED":
            eye_col = QColor(125, 155, 185, 175)
            iris_col = QColor(95, 130, 165, 170)
        elif st == "ERROR":
            eye_col = QColor("#FF6B81")
            iris_col = QColor("#FF2A4B")
        elif st == "ACTIVE":
            eye_col = QColor("#FFFFFF")
            iris_col = QColor("#00F2FF")
        else:
            eye_col = QColor("#6BE8FF") if not self._hovered else QColor("#FFFFFF")
            iris_col = QColor("#00E5FF")

        ew = rad * 1.18
        eh = rad * 0.68
        eye_path = QPainterPath()
        eye_path.moveTo(cx - ew, cy)
        eye_path.quadTo(cx, cy - eh * 1.35, cx + ew, cy)
        eye_path.quadTo(cx, cy + eh * 1.35, cx - ew, cy)
        p.setPen(QPen(eye_col, 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(eye_path)

        # Inner cyber lens / pupil
        p.setPen(QPen(iris_col, 1.5))
        p.drawEllipse(QPointF(cx, cy), rad * 0.34, rad * 0.34)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FF2846") if st == "ACTIVE" else iris_col)
        p.drawEllipse(QPointF(cx, cy), rad * 0.14, rad * 0.14)

        # Scanning laser line during ACTIVATING
        if st == "ACTIVATING":
            scan_y = cy - eh + (2.0 * eh) * (0.5 + 0.5 * math.sin(self._phase * 2.5))
            p.setPen(QPen(QColor(0, 245, 255, 210), 1.4))
            p.drawLine(QPointF(cx - ew * 0.8, scan_y), QPointF(cx + ew * 0.8, scan_y))

        # 5. State micro-badges (LIVE dot, PAUSED bars, ERROR !)
        if st == "ACTIVE":
            # Crisp red LIVE dot + tiny LIVE tag
            p.setPen(QPen(QColor("#050811"), 1.2))
            p.setBrush(QColor("#FF243C"))
            p.drawEllipse(QPointF(w - 7.0, 7.0), 4.2, 4.2)
            p.setPen(QColor("#FF6B81"))
            f = QFont("Segoe UI", 6, QFont.Bold)
            p.setFont(f)
            p.drawText(QRectF(0, h - 10.5, w, 9.5), Qt.AlignCenter, "LIVE")
        elif st == "PAUSED":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#9FB8D4"))
            p.drawRect(QRectF(w - 10.5, 4.0, 2.2, 6.0))
            p.drawRect(QRectF(w - 6.8, 4.0, 2.2, 6.0))
        elif st == "ERROR":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FF2A4B"))
            p.drawEllipse(QPointF(w - 7.0, 7.0), 4.5, 4.5)
            p.setPen(QColor("#FFFFFF"))
            p.setFont(QFont("Segoe UI", 6, QFont.Bold))
            p.drawText(QRectF(w - 11.5, 2.5, 9.0, 9.0), Qt.AlignCenter, "!")

