"""ROCKET AI — Left & Right Command Centre Holographic Panels."""

from __future__ import annotations

import math
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from tools.system_control import SystemController
from ui.hud_widgets import (
    CyanTelemetryBar,
    TacticalCommandButton,
    TacticalHudPanel,
    make_tactical_icon,
)


def _panel_header_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        "color: #E8FAFF; font-size: 12px; font-weight: 800; "
        "letter-spacing: 1.4px; background: transparent;"
    )
    return lbl


# Intricate vectorized continent coordinates in normalized [0..1] map box (for Holographic World Map)
_CONTINENTS: list[list[tuple[float, float]]] = [
    # North & Central America
    [
        (0.08, 0.21), (0.14, 0.17), (0.21, 0.18), (0.25, 0.21), (0.29, 0.20),
        (0.32, 0.23), (0.31, 0.27), (0.35, 0.28), (0.33, 0.33), (0.29, 0.38),
        (0.28, 0.42), (0.25, 0.41), (0.23, 0.46), (0.26, 0.50), (0.23, 0.49),
        (0.19, 0.44), (0.15, 0.36), (0.13, 0.27), (0.09, 0.25),
    ],
    # Greenland
    [(0.34, 0.11), (0.42, 0.09), (0.44, 0.16), (0.39, 0.21), (0.35, 0.18)],
    # South America
    [
        (0.26, 0.51), (0.30, 0.51), (0.35, 0.55), (0.39, 0.61), (0.37, 0.69),
        (0.33, 0.77), (0.30, 0.86), (0.28, 0.87), (0.26, 0.78), (0.25, 0.65),
        (0.24, 0.56),
    ],
    # UK & Ireland
    [(0.44, 0.23), (0.46, 0.22), (0.465, 0.27), (0.44, 0.27)],
    # Continental Europe & Scandinavia
    [
        (0.47, 0.26), (0.49, 0.21), (0.52, 0.16), (0.57, 0.16), (0.58, 0.23),
        (0.59, 0.30), (0.55, 0.34), (0.51, 0.33), (0.48, 0.35), (0.45, 0.33),
    ],
    # Africa
    [
        (0.45, 0.38), (0.51, 0.37), (0.57, 0.39), (0.61, 0.45), (0.63, 0.49),
        (0.60, 0.59), (0.57, 0.69), (0.53, 0.74), (0.50, 0.65), (0.48, 0.54),
        (0.44, 0.48), (0.43, 0.42),
    ],
    # Madagascar
    [(0.61, 0.64), (0.63, 0.62), (0.63, 0.70), (0.61, 0.70)],
    # Eurasia & Middle East & India & SE Asia
    [
        (0.58, 0.18), (0.67, 0.15), (0.78, 0.16), (0.88, 0.20), (0.91, 0.24),
        (0.86, 0.30), (0.85, 0.37), (0.81, 0.43), (0.77, 0.51), (0.74, 0.46),
        (0.70, 0.52), (0.67, 0.44), (0.63, 0.44), (0.60, 0.38), (0.58, 0.31),
    ],
    # Japan Archipelago
    [(0.86, 0.31), (0.88, 0.29), (0.885, 0.35), (0.86, 0.36)],
    # Maritime SE Asia (Sumatra/Borneo/Java)
    [(0.75, 0.54), (0.82, 0.53), (0.83, 0.58), (0.77, 0.59)],
    # Australia & New Zealand
    [(0.78, 0.64), (0.85, 0.62), (0.89, 0.67), (0.88, 0.75), (0.82, 0.77), (0.77, 0.72)],
    [(0.91, 0.75), (0.93, 0.74), (0.92, 0.80), (0.90, 0.79)],
]

_NETWORK_NODES: list[tuple[float, float]] = [
    (0.24, 0.34),  # North America Hub
    (0.32, 0.61),  # South America Relay
    (0.51, 0.28),  # Europe Hub
    (0.54, 0.53),  # Africa Relay
    (0.75, 0.34),  # Asia Hub
    (0.83, 0.70),  # Oceania Relay
]

_NETWORK_LINKS: list[tuple[int, int]] = [
    (0, 2),
    (0, 1),
    (2, 4),
    (2, 3),
    (3, 4),
    (4, 5),
    (1, 3),
]


class GlobalTacticalMapWidget(TacticalHudPanel):
    """Left Panel A: Animated holographic world map with local interface telemetry."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("GLOBAL TACTICAL ACCESS", angle_side="left", parent=parent)
        self._phase = 0.0
        self._quality = "balanced"
        self._net_status = "LOCAL LINK: STANDBY"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(4)
        lay.addWidget(_panel_header_label("GLOBAL TACTICAL\nACCESS"))
        lay.addStretch(1)

        self.meta_lbl = QLabel("NET IO: IDLE  •  MODE: VISUAL TELEMETRY")
        self.meta_lbl.setStyleSheet(
            "color: #7CE4FF; font-size: 9.5px; font-weight: 700; "
            "letter-spacing: 0.7px; background: transparent;"
        )
        lay.addWidget(self.meta_lbl)

    def set_quality(self, quality: str) -> None:
        self._quality = quality

    def update_network_meta(self, online: bool, kbps: float) -> None:
        link = "ACTIVE" if online else "OFFLINE"
        self.meta_lbl.setText(f"LINK: {link}  •  IO: {kbps:.1f} KB/s  •  SYS TELEMETRY")

    def advance_phase(self, step: float) -> None:
        self._phase = (self._phase + step) % (math.tau * 4.0)
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        map_rect = QRectF(14.0, 40.0, w - 28.0, max(60.0, h - 66.0))

        # Subtle latitude/longitude reticle lines
        p.setPen(QPen(QColor(0, 217, 255, 28), 0.9))
        for i in range(1, 5):
            y = map_rect.top() + map_rect.height() * (i / 5.0)
            p.drawLine(QPointF(map_rect.left(), y), QPointF(map_rect.right(), y))
        for j in range(1, 7):
            x = map_rect.left() + map_rect.width() * (j / 7.0)
            p.drawLine(QPointF(x, map_rect.top()), QPointF(x, map_rect.bottom()))

        # Continents silhouette in luminous cyan/blue
        for poly_pts in _CONTINENTS:
            poly = QPolygonF([
                QPointF(map_rect.left() + px * map_rect.width(), map_rect.top() + py * map_rect.height())
                for px, py in poly_pts
            ])
            p.setPen(QPen(QColor(0, 217, 255, 195), 1.25))
            p.setBrush(QColor(8, 138, 255, 84))
            p.drawPolygon(poly)

        # Curved network relay arcs
        for i, (a, b) in enumerate(_NETWORK_LINKS):
            ax, ay = _NETWORK_NODES[a]
            bx, by = _NETWORK_NODES[b]
            p1 = QPointF(map_rect.left() + ax * map_rect.width(), map_rect.top() + ay * map_rect.height())
            p2 = QPointF(map_rect.left() + bx * map_rect.width(), map_rect.top() + by * map_rect.height())
            ctrl = QPointF((p1.x() + p2.x()) * 0.5, min(p1.y(), p2.y()) - 14.0)
            path = QPainterPath(p1)
            path.quadTo(ctrl, p2)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 217, 255, 95), 1.0))
            p.drawPath(path)

            if self._quality != "low":
                t = (self._phase * 0.25 + i * 0.17) % 1.0
                # Quadratic Bezier point at t
                mt = 1.0 - t
                qx = mt * mt * p1.x() + 2 * mt * t * ctrl.x() + t * t * p2.x()
                qy = mt * mt * p1.y() + 2 * mt * t * ctrl.y() + t * t * p2.y()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 210))
                p.drawEllipse(QPointF(qx, qy), 2.0, 2.0)

        # Glowing scan nodes
        p.setPen(Qt.NoPen)
        for idx, (nx, ny) in enumerate(_NETWORK_NODES):
            pt = QPointF(map_rect.left() + nx * map_rect.width(), map_rect.top() + ny * map_rect.height())
            pulse = 0.5 + 0.5 * math.sin(self._phase * 2.2 + idx * 1.1)
            col = QColor("#FF304F") if idx == 4 and self._alert_state == "error" else QColor("#00D9FF")
            p.setBrush(QColor(col.red(), col.green(), col.blue(), int(55 + 65 * pulse)))
            p.drawEllipse(pt, 5.0 + pulse * 3.0, 5.0 + pulse * 3.0)
            p.setBrush(QColor("#E8FCFF"))
            p.drawEllipse(pt, 2.0, 2.0)

        # Sweeping vertical scan beam
        if self._quality != "low":
            scan_t = (self._phase * 0.14) % 1.0
            sx = map_rect.left() + scan_t * map_rect.width()
            sg = QLinearGradient(sx - 18.0, 0, sx + 2.0, 0)
            sg.setColorAt(0.0, QColor(0, 217, 255, 0))
            sg.setColorAt(1.0, QColor(0, 217, 255, 75))
            p.fillRect(QRectF(sx - 18.0, map_rect.top(), 20.0, map_rect.height()), sg)
            p.setPen(QPen(QColor(0, 217, 255, 190), 1.3))
            p.drawLine(QPointF(sx, map_rect.top()), QPointF(sx, map_rect.bottom()))


class ListeningWaveformWidget(TacticalHudPanel):
    """Left Panel B: Live reactive voice & speech audio waveform oscilloscope."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("IDLE", angle_side="left", parent=parent)
        self._mode = "IDLE"  # IDLE | LISTENING | PROCESSING | SPEAKING | ERROR
        self._phase = 0.0
        self._audio_level = 0.0
        self._target_level = 0.0
        self._quality = "balanced"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 10)
        lay.setSpacing(2)

        top = QHBoxLayout()
        self.header_lbl = _panel_header_label("IDLE")
        self.badge_lbl = QLabel("STANDBY")
        self.badge_lbl.setStyleSheet(
            "color: #00D9FF; font-size: 9.5px; font-weight: 800; letter-spacing: 0.8px; background: transparent;"
        )
        top.addWidget(self.header_lbl)
        top.addStretch(1)
        top.addWidget(self.badge_lbl)
        lay.addLayout(top)
        lay.addStretch(1)

        self.transcript_lbl = QLabel("Microphone offline — click Mic to speak")
        self.transcript_lbl.setStyleSheet(
            "color: #8CDFFF; font-size: 10px; background: transparent;"
        )
        lay.addWidget(self.transcript_lbl)

    def set_quality(self, quality: str) -> None:
        self._quality = quality

    def set_mode(self, mode: str, subtitle: str = "") -> None:
        m = (mode or "IDLE").upper()
        self._mode = m
        if m == "LISTENING":
            self.header_lbl.setText("LISTENING...")
            self.badge_lbl.setText("● LIVE MIC")
            self.badge_lbl.setStyleSheet("color: #00F5C4; font-size: 9.5px; font-weight: 800; background: transparent;")
            self.set_alert_state("active")
        elif m == "PROCESSING":
            self.header_lbl.setText("PROCESSING...")
            self.badge_lbl.setText("AI THINKING")
            self.badge_lbl.setStyleSheet("color: #00D9FF; font-size: 9.5px; font-weight: 800; background: transparent;")
            self.set_alert_state("active")
        elif m == "SPEAKING":
            self.header_lbl.setText("SPEAKING...")
            self.badge_lbl.setText("VOICE OUT")
            self.badge_lbl.setStyleSheet("color: #56E0FF; font-size: 9.5px; font-weight: 800; background: transparent;")
            self.set_alert_state("active")
        elif m == "ERROR":
            self.header_lbl.setText("ALERT")
            self.badge_lbl.setText("FAULT")
            self.badge_lbl.setStyleSheet("color: #FF304F; font-size: 9.5px; font-weight: 800; background: transparent;")
            self.set_alert_state("error")
        else:
            self.header_lbl.setText("IDLE")
            self.badge_lbl.setText("STANDBY")
            self.badge_lbl.setStyleSheet("color: #7AC4E6; font-size: 9.5px; font-weight: 800; background: transparent;")
            self.set_alert_state("normal")
        if subtitle:
            self.transcript_lbl.setText(subtitle[:46])
        self.update()

    def set_audio_level(self, level: float) -> None:
        self._target_level = max(0.0, min(1.0, float(level)))

    def advance_phase(self, step: float) -> None:
        self._phase = (self._phase + step * 2.2) % (math.tau * 8.0)
        self._audio_level += (self._target_level - self._audio_level) * 0.35
        self._target_level *= 0.88
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cy = h * 0.56
        left = 18.0
        right = w - 18.0
        span = max(20.0, right - left)

        if self._mode == "LISTENING":
            amp_base = 8.0 + self._audio_level * (h * 0.30)
            bar_col = QColor("#00D9FF")
        elif self._mode == "SPEAKING":
            amp_base = 7.0 + max(0.25, self._audio_level) * (h * 0.28)
            bar_col = QColor("#30E8FF")
        elif self._mode == "PROCESSING":
            amp_base = 11.0 + 5.0 * abs(math.sin(self._phase * 1.6))
            bar_col = QColor("#087BFF")
        elif self._mode == "ERROR":
            amp_base = 9.0
            bar_col = QColor("#FF304F")
        else:
            amp_base = 4.2
            bar_col = QColor("#087BFF")

        # Center horizontal laser guide line
        p.setPen(QPen(QColor(bar_col.red(), bar_col.green(), bar_col.blue(), 80), 1.0))
        p.drawLine(QPointF(left, cy), QPointF(right, cy))

        # Symmetrical futuristic spectral bars matching the reference oscilloscope
        bars = 34 if self._quality == "low" else 56
        step_x = span / float(bars)
        p.setPen(Qt.NoPen)
        for i in range(bars):
            norm = i / float(max(1, bars - 1))
            env = math.sin(norm * math.pi) ** 1.35
            wave = (
                0.55 * abs(math.sin(self._phase * 1.9 + norm * 11.0))
                + 0.45 * abs(math.cos(self._phase * 2.8 - norm * 17.5))
            )
            bh = max(1.8, amp_base * env * wave)
            x = left + i * step_x
            bw = max(1.4, step_x * 0.56)

            glow_c = QColor(bar_col.red(), bar_col.green(), bar_col.blue(), 85)
            p.setBrush(glow_c)
            p.drawRoundedRect(QRectF(x - 1.0, cy - bh - 2.0, bw + 2.0, (bh + 2.0) * 2.0), 1.5, 1.5)

            core_c = QColor(200, 252, 255, 225) if bh > 8.0 else bar_col
            p.setBrush(core_c)
            p.drawRoundedRect(QRectF(x, cy - bh, bw, bh * 2.0), 1.0, 1.0)


class CommandsMenuPanel(TacticalHudPanel):
    """Left Panel C: Functional 7-button tactical commands launcher."""

    command_triggered = Signal(str)

    COMMANDS: list[tuple[str, str, str]] = [
        ("scan", "TACTICAL SCAN", "tactical_scan"),
        ("apps", "OPEN APPS", "open_apps"),
        ("system", "CONTROL SYSTEM", "control_system"),
        ("weapons", "WEAPONS STATUS", "weapons_status"),
        ("info", "GET INFORMATION", "get_information"),
        ("files", "MANAGE FILES", "manage_files"),
        ("automate", "AUTOMATE TASKS", "automate_tasks"),
    ]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("COMMANDS", angle_side="left", red_trim=True, parent=parent)
        self.buttons: dict[str, TacticalCommandButton] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        lay.addWidget(_panel_header_label("COMMANDS"))

        for icon_kind, label, key in self.COMMANDS:
            btn = TacticalCommandButton(icon_kind, label)
            btn.clicked.connect(lambda _c=False, k=key: self.command_triggered.emit(k))
            lay.addWidget(btn)
            self.buttons[key] = btn

        lay.addStretch(1)

    def set_weapons_armed(self, armed: bool) -> None:
        btn = self.buttons.get("weapons_status")
        if btn is not None:
            btn.set_armed(armed)


class AIProcessingStatusWidget(TacticalHudPanel):
    """Right Panel A: Circular holographic scanning HUD + live AI pipeline state list."""

    STATES = ("ANALYZING", "PROCESSING", "LEARNING", "ADAPTING", "READY")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("AI PROCESSING STATUS", angle_side="right", parent=parent)
        self._active_state = "READY"
        self._angle = 0.0
        self._quality = "balanced"
        self._state_labels: dict[str, QLabel] = {}
        self._dot_widgets: dict[str, _RadioTargetDot] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(8)
        root.addWidget(_panel_header_label("AI PROCESSING STATUS"))

        body = QHBoxLayout()
        body.setSpacing(10)

        # Left side: animated circular radar canvas placeholder
        self._radar_spacer = QWidget()
        self._radar_spacer.setMinimumSize(116, 116)
        self._radar_spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        body.addWidget(self._radar_spacer, 5)

        # Right side: 5 live pipeline status indicators
        list_col = QVBoxLayout()
        list_col.setSpacing(7)
        list_col.addStretch(1)
        for st in self.STATES:
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = _RadioTargetDot()
            lbl = QLabel(st)
            lbl.setStyleSheet(
                "color: #82C4DF; font-size: 11px; font-weight: 700; "
                "letter-spacing: 0.9px; background: transparent;"
            )
            row.addWidget(dot)
            row.addWidget(lbl, 1)
            list_col.addLayout(row)
            self._dot_widgets[st] = dot
            self._state_labels[st] = lbl
        list_col.addStretch(1)
        body.addLayout(list_col, 4)

        root.addLayout(body, 1)
        self.set_processing_state("READY")

    def set_quality(self, quality: str) -> None:
        self._quality = quality

    def set_processing_state(self, state: str) -> None:
        target = (state or "READY").upper()
        if target not in self.STATES:
            target = "READY"
        self._active_state = target
        for st in self.STATES:
            active = st == target
            self._dot_widgets[st].set_active(active)
            col = "#00F5FF" if active else "#7CB7D4"
            wt = 800 if active else 600
            self._state_labels[st].setStyleSheet(
                f"color: {col}; font-size: 11px; font-weight: {wt}; "
                "letter-spacing: 0.9px; background: transparent;"
            )
        self.set_alert_state("active" if target != "READY" else "normal")
        self.update()

    def advance_phase(self, step: float) -> None:
        speed = 2.6 if self._active_state in ("ANALYZING", "PROCESSING") else 0.9
        self._angle = (self._angle + math.degrees(step) * speed) % 360.0
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        rect = self._radar_spacer.geometry()
        if rect.width() < 30 or rect.height() < 30:
            return

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx = float(rect.center().x())
        cy = float(rect.center().y())
        rad = min(rect.width(), rect.height()) * 0.44

        # Concentric glowing radar circles + crosshairs
        for f, alpha in [(1.0, 175), (0.72, 110), (0.44, 90), (0.18, 150)]:
            p.setPen(QPen(QColor(0, 217, 255, alpha), 1.15))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), rad * f, rad * f)

        p.setPen(QPen(QColor(0, 217, 255, 65), 1.0))
        p.drawLine(QPointF(cx - rad, cy), QPointF(cx + rad, cy))
        p.drawLine(QPointF(cx, cy - rad), QPointF(cx, cy + rad))

        # Rotating sweep wedge
        if self._quality != "low":
            sweep = QConicalGradient(QPointF(cx, cy), -self._angle)
            sweep.setColorAt(0.0, QColor(0, 217, 255, 145))
            sweep.setColorAt(0.18, QColor(0, 217, 255, 32))
            sweep.setColorAt(0.24, QColor(0, 217, 255, 0))
            sweep.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(sweep)
            p.drawEllipse(QPointF(cx, cy), rad, rad)

        # Bright rotating outer segmented arc
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#00D9FF"), 2.2, Qt.SolidLine, Qt.RoundCap))
        r_outer = QRectF(cx - rad * 1.03, cy - rad * 1.03, rad * 2.06, rad * 2.06)
        p.drawArc(r_outer, int((-self._angle) * 16), 70 * 16)
        p.drawArc(r_outer, int((-self._angle + 180) * 16), 70 * 16)


class _RadioTargetDot(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._active = False
        self.setFixedSize(14, 14)

    def set_active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = 7.0, 7.0
        col = QColor("#00F0FF") if self._active else QColor(0, 217, 255, 110)
        p.setPen(QPen(col, 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), 5.2, 5.2)
        if self._active:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QPointF(cx, cy), 2.6, 2.6)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 217, 255, 95))
            p.drawEllipse(QPointF(cx, cy), 1.6, 1.6)


class SystemStatusPanel(TacticalHudPanel):
    """Right Panel B: Live OS CPU, RAM, STORAGE & NETWORK telemetry bars."""

    def __init__(self, system_ctrl: SystemController, parent: QWidget | None = None) -> None:
        super().__init__("SYSTEM STATUS", angle_side="right", parent=parent)
        self.system_ctrl = system_ctrl

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(9)
        lay.addWidget(_panel_header_label("SYSTEM STATUS"))

        self.cpu_bar = CyanTelemetryBar("CPU")
        self.ram_bar = CyanTelemetryBar("RAM")
        self.storage_bar = CyanTelemetryBar("STORAGE")
        self.network_bar = CyanTelemetryBar("NETWORK")

        lay.addWidget(self.cpu_bar)
        lay.addWidget(self.ram_bar)
        lay.addWidget(self.storage_bar)
        lay.addWidget(self.network_bar)
        lay.addStretch(1)

        # Backwards-compatible aliases used in telemetry tests
        self.cpu_val_lbl = self.cpu_bar.val_lbl
        self.ram_val_lbl = self.ram_bar.val_lbl

    def refresh(self) -> dict:
        data = self.system_ctrl.get_live_hud_telemetry()
        self.cpu_bar.set_value(data["cpu_percent"], f"CPU Load: {data['cpu_percent']}%")
        self.ram_bar.set_value(
            data["ram_percent"],
            f"RAM: {data['ram_used_gb']} / {data['ram_total_gb']} GB ({data['ram_percent']}%)",
        )
        self.storage_bar.set_value(
            data["storage_percent"],
            f"System Drive: {data['storage_free_gb']} GB free of {data['storage_total_gb']} GB",
        )
        link_txt = "Online" if data["network_online"] else "Offline"
        self.network_bar.set_value(
            data["network_percent"],
            f"Network {link_txt} • {data['network_kbps']} KB/s",
        )
        return data


class TodayTelemetryPanel(TacticalHudPanel):
    """Right Panel C: Real-time Date, Clock, Weather (when configured), and Location (with permission)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("TODAY", angle_side="right", parent=parent)
        self._location_permission = False
        self._location_label = ""
        self._weather_text = "Offline / Local Mode"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        lay.addWidget(_panel_header_label("TODAY"))

        self.date_lbl = self._add_info_row(lay, "calendar", "---")
        self.time_lbl = self._add_info_row(lay, "clock", "--:-- --")
        self.weather_lbl = self._add_info_row(lay, "weather", "Weather: Local Mode")
        self.location_lbl = self._add_info_row(lay, "location", "Location: Permission off")
        lay.addStretch(1)

        self.refresh_clock()

    def _add_info_row(self, parent_lay: QVBoxLayout, icon_kind: str, initial_text: str) -> QLabel:
        row = QHBoxLayout()
        row.setSpacing(10)
        ic = QLabel()
        ic.setFixedSize(20, 20)
        ic.setPixmap(make_tactical_icon(icon_kind, "#00D9FF", 18).pixmap(18, 18))
        ic.setStyleSheet("background: transparent;")
        lbl = QLabel(initial_text)
        lbl.setStyleSheet(
            "color: #E8FAFF; font-size: 12px; font-weight: 600; "
            "letter-spacing: 0.4px; background: transparent;"
        )
        row.addWidget(ic)
        row.addWidget(lbl, 1)
        parent_lay.addLayout(row)
        return lbl

    def configure_privacy(self, location_permission: bool, location_label: str = "") -> None:
        self._location_permission = bool(location_permission)
        self._location_label = (location_label or "").strip()
        self.refresh_clock()

    def set_weather_status(self, summary: str) -> None:
        self._weather_text = (summary or "").strip() or "Offline / Local Mode"
        self.weather_lbl.setText(self._weather_text)

    def refresh_clock(self) -> None:
        now = datetime.now()
        self.date_lbl.setText(now.strftime("%a, %b %d, %Y").upper())
        self.time_lbl.setText(now.strftime("%I:%M %p").lstrip("0"))
        self.weather_lbl.setText(self._weather_text)
        if self._location_permission and self._location_label:
            self.location_lbl.setText(self._location_label)
        elif self._location_permission:
            self.location_lbl.setText("Location: Enabled (Set city in Settings)")
        else:
            self.location_lbl.setText("Location: Permission required")
