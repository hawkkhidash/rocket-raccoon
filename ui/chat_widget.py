"""ROCKET AI — Full Command Centre Home Widget (3-Column HUD + Rocket Stage + Futuristic Command Bar)."""

from __future__ import annotations

import math
from pathlib import Path
import tempfile
import time

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.vision_service import (
    VISION_ACTIVE,
    VISION_ACTIVATING,
    VISION_ERROR,
    VISION_OFF,
    VISION_PAUSED,
)
from tools.system_control import SystemController
from ui.command_panels import (
    AIProcessingStatusWidget,
    CommandsMenuPanel,
    GlobalTacticalMapWidget,
    ListeningWaveformWidget,
    SystemStatusPanel,
    TodayTelemetryPanel,
)
from ui.hud_widgets import make_tactical_icon
from ui.orb_widget import AssistantOrbWidget


class RocketVisionButton(QPushButton):
    """Futuristic circular Screen Vision toggle with 5 visual states."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.vision_state = VISION_OFF
        self._pulse = 0.0
        self.setFixedSize(40, 40)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("ROCKET VISION — Live Screen Awareness (Off)")

        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._step_pulse)

    def set_vision_state(self, state: str, detail: str = "") -> None:
        st = (state or VISION_OFF).upper()
        self.vision_state = st
        if st in (VISION_ACTIVATING, VISION_ACTIVE):
            if not self._anim_timer.isActive():
                self._anim_timer.start(60)
        else:
            self._anim_timer.stop()
        tips = {
            VISION_OFF: "ROCKET VISION — Click to share screen (Off)",
            VISION_ACTIVATING: "ROCKET VISION — Initializing capture...",
            VISION_ACTIVE: f"ROCKET VISION — LIVE ({detail or 'Sharing screen'}) — Click to stop",
            VISION_PAUSED: "ROCKET VISION — Paused (Click to stop)",
            VISION_ERROR: f"ROCKET VISION — Error: {detail or 'Check capture source'}",
        }
        self.setToolTip(tips.get(st, "ROCKET VISION"))
        self.update()

    def _step_pulse(self) -> None:
        self._pulse = (self._pulse + 0.16) % (math.pi * 2.0)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cx, cy = w * 0.5, h * 0.5
        r = min(w, h) * 0.5 - 3.0

        st = self.vision_state
        if st == VISION_ACTIVE:
            bg_c = QColor(0, 217, 255, 42)
            ring_c = QColor("#00D9FF")
            eye_c = QColor("#E8FCFF")
        elif st == VISION_ACTIVATING:
            bg_c = QColor(8, 123, 255, 40)
            ring_c = QColor("#00D9FF")
            eye_c = QColor("#98EEFF")
        elif st == VISION_PAUSED:
            bg_c = QColor(4, 14, 30, 175)
            ring_c = QColor("#FFB830")
            eye_c = QColor("#FFD07A")
        elif st == VISION_ERROR:
            bg_c = QColor(255, 48, 79, 36)
            ring_c = QColor("#FF304F")
            eye_c = QColor("#FF7A90")
        else:
            bg_c = QColor(4, 15, 32, 185)
            ring_c = QColor(0, 217, 255, 130)
            eye_c = QColor("#00D9FF")

        p.setBrush(bg_c)
        p.setPen(QPen(ring_c, 1.7))
        p.drawEllipse(QPointF(cx, cy), r, r)

        if st == VISION_ACTIVATING:
            deg = int((self._pulse * 57.3 * 3.0) % 360)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#00F5FF"), 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(cx - r, cy - r, r * 2, r * 2), deg * 16, 110 * 16)

        # Eye silhouette
        ew = r * 0.62
        eh = r * 0.36
        eye_path = QPainterPath()
        eye_path.moveTo(cx - ew, cy)
        eye_path.quadTo(cx, cy - eh * 1.45, cx + ew, cy)
        eye_path.quadTo(cx, cy + eh * 1.45, cx - ew, cy)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(eye_c, 1.6))
        p.drawPath(eye_path)
        p.setPen(Qt.NoPen)
        p.setBrush(eye_c)
        p.drawEllipse(QPointF(cx, cy), r * 0.21, r * 0.21)

        if st == VISION_ACTIVE:
            p.setBrush(QColor("#FF304F"))
            p.drawEllipse(QPointF(w - 7.0, 7.0), 3.6, 3.6)


class _MicOrbButton(QPushButton):
    """Glowing circular cyan Microphone button matching the reference bottom Command Bar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._listening = False
        self._pulse = 0.0
        self.setFixedSize(46, 46)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Toggle Continuous Voice Listening")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def set_listening(self, active: bool) -> None:
        self._listening = active
        if active:
            if not self._timer.isActive():
                self._timer.start(45)
        else:
            self._timer.stop()
            self._pulse = 0.0
        self.update()

    def _tick(self) -> None:
        self._pulse = (self._pulse + 0.18) % (math.pi * 2.0)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = self.width() * 0.5, self.height() * 0.5
        r = min(self.width(), self.height()) * 0.5 - 3.0

        if self._listening:
            glow_a = int(125 + 85 * (0.5 + 0.5 * math.sin(self._pulse * 2.0)))
            g = QRadialGradient(QPointF(cx, cy), r + 4.0)
            g.setColorAt(0.0, QColor(0, 217, 255, glow_a))
            g.setColorAt(1.0, QColor(0, 217, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), r + 4.0, r + 4.0)
            fill = QColor(0, 175, 235, 195)
            border = QColor("#00F5FF")
            mic_col = QColor("#FFFFFF")
        else:
            fill = QColor(6, 28, 58, 220)
            border = QColor("#00D9FF")
            mic_col = QColor("#00D9FF")

        p.setBrush(fill)
        p.setPen(QPen(border, 2.0))
        p.drawEllipse(QPointF(cx, cy), r - 2.0, r - 2.0)

        # Crisp vector microphone
        p.setPen(QPen(mic_col, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(mic_col if self._listening else Qt.NoBrush)
        p.drawRoundedRect(QRectF(cx - 3.5, cy - 10.0, 7.0, 11.5), 3.5, 3.5)
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(cx - 6.8, cy - 5.0, 13.6, 12.0), 195 * 16, 150 * 16)
        p.drawLine(QPointF(cx, cy + 7.2), QPointF(cx, cy + 11.5))
        p.drawLine(QPointF(cx - 4.2, cy + 11.5), QPointF(cx + 4.2, cy + 11.5))


class _CommandBarPill(QFrame):
    """Chamfered dark-navy glowing cyan holographic Command Bar container."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "Idle"
        self._quality = "balanced"
        self.setAttribute(Qt.WA_TranslucentBackground)

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.update()

    def set_quality(self, quality: str) -> None:
        self._quality = quality
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cham = 24.0
        poly = QPolygonF([
            QPointF(cham, 3.0),
            QPointF(w - cham, 3.0),
            QPointF(w - 4.0, h * 0.5),
            QPointF(w - cham, h - 3.0),
            QPointF(cham, h - 3.0),
            QPointF(4.0, h * 0.5),
        ])

        bg = QLinearGradient(0, 0, w, 0)
        bg.setColorAt(0.0, QColor(4, 18, 42, 232))
        bg.setColorAt(0.5, QColor(3, 14, 34, 242))
        bg.setColorAt(1.0, QColor(4, 18, 42, 232))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawPolygon(poly)

        rim_c = QColor("#FF304F") if self._state == "Error" else (
            QColor("#5EEFFF") if self._state in ("Listening", "Thinking", "Executing", "Speaking") else QColor("#00D9FF")
        )
        p.setBrush(Qt.NoBrush)
        if self._quality != "low":
            p.save()
            p.setCompositionMode(QPainter.CompositionMode_Plus)
            p.setPen(QPen(QColor(rim_c.red(), rim_c.green(), rim_c.blue(), 95), 7.5))
            p.drawPolygon(poly)
            p.restore()
        p.setPen(QPen(rim_c, 2.2))
        p.drawPolygon(poly)
        p.setPen(QPen(QColor(210, 252, 255, 195), 0.9))
        p.drawPolyline(QPolygonF([QPointF(cham + 8.0, 3.0), QPointF(w - cham - 8.0, 3.0)]))


class HomeChatWidget(QWidget):
    """Complete ROCKET AI Command Centre interface (replaces legacy dashboard/chat UI)."""

    send_requested = Signal(str)
    mic_toggled = Signal()
    stop_speaking_requested = Signal()
    screen_look_requested = Signal()
    vision_toggled = Signal()
    vision_pause_toggled = Signal()
    vision_stop_requested = Signal()
    vision_quality_changed = Signal(str)
    open_apps_requested = Signal()
    open_files_requested = Signal()
    game_mode_requested = Signal()
    command_shortcut_requested = Signal(str)

    def __init__(self, system_ctrl: SystemController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.system_ctrl = system_ctrl
        self._busy = False
        self._speaking = False
        self._listening = False
        self._quality = "balanced"
        self._pending_attachments: list[str] = []
        self.setAcceptDrops(True)
        self._build_ui()

        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.timeout.connect(self._refresh_live_panels)
        self._telemetry_timer.start(2000)

        self._hud_anim_timer = QTimer(self)
        self._hud_anim_timer.timeout.connect(self._tick_side_panels)
        self._hud_anim_timer.start(55)
        self._refresh_live_panels()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_live_panels()
        if not self._telemetry_timer.isActive():
            self._telemetry_timer.start(2000)
        if not self._hud_anim_timer.isActive():
            self._hud_anim_timer.start(55 if self._quality != "low" else 110)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._telemetry_timer.stop()
        self._hud_anim_timer.stop()
        super().hideEvent(event)

    def cleanup(self) -> None:
        self._telemetry_timer.stop()
        self._hud_anim_timer.stop()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 4, 18, 12)
        root.setSpacing(6)

        # === MAIN 3-COLUMN TACTICAL COMMAND CENTRE STAGE ===
        stage = QHBoxLayout()
        stage.setSpacing(14)

        # LEFT COLUMN: Panel A (Global Tactical Access) + Panel B (Listening) + Panel C (Commands)
        left_col = QVBoxLayout()
        left_col.setSpacing(10)
        self.left_container = QWidget()
        self.left_container.setMinimumWidth(235)
        self.left_container.setMaximumWidth(355)
        self.left_container.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        lc_lay = QVBoxLayout(self.left_container)
        lc_lay.setContentsMargins(0, 0, 0, 0)
        lc_lay.setSpacing(10)

        self.map_panel = GlobalTacticalMapWidget()
        self.map_panel.setMinimumHeight(145)
        self.listening_panel = ListeningWaveformWidget()
        self.listening_panel.setMinimumHeight(92)
        self.listening_panel.setMaximumHeight(124)
        self.commands_panel = CommandsMenuPanel()
        self.commands_panel.command_triggered.connect(self.command_shortcut_requested.emit)

        lc_lay.addWidget(self.map_panel, 3)
        lc_lay.addWidget(self.listening_panel, 2)
        lc_lay.addWidget(self.commands_panel, 5)
        left_col.addWidget(self.left_container)
        stage.addLayout(left_col, 24)

        # CENTRE COLUMN: Hologram Rocket Raccoon Stage + Toast + Bottom Command Bar
        center_col = QVBoxLayout()
        center_col.setSpacing(2)

        self.center_stack = QStackedWidget()
        self.center_stack.setStyleSheet("background: transparent;")

        # Page 0: Pure Futuristic Rocket Hologram Stage
        holo_page = QWidget()
        holo_page.setStyleSheet("background: transparent;")
        holo_lay = QVBoxLayout(holo_page)
        holo_lay.setContentsMargins(0, 0, 0, 0)
        holo_lay.setSpacing(4)

        self.status_label = QLabel("")
        self.status_label.setVisible(False)

        self.transcript_preview = QLabel("")
        self.transcript_preview.setAlignment(Qt.AlignCenter)
        self.transcript_preview.setStyleSheet(
            "color: #00D9FF; font-style: italic; font-weight: 700; font-size: 12px; background: transparent;"
        )
        self.transcript_preview.setVisible(False)
        holo_lay.addWidget(self.transcript_preview)

        self.orb = AssistantOrbWidget()
        holo_lay.addWidget(self.orb, 1)

        # Floating frosted HUD response banner (appears cleanly when Rocket replies)
        self.response_banner = QFrame()
        self.response_banner.setStyleSheet(
            "QFrame { background-color: rgba(4, 15, 32, 0.90); "
            "border: 1.2px solid rgba(0, 217, 255, 0.65); border-radius: 10px; }"
        )
        rb_lay = QHBoxLayout(self.response_banner)
        rb_lay.setContentsMargins(12, 6, 10, 6)
        rb_lay.setSpacing(8)
        self.current_response_label = QLabel("")
        self.current_response_label.setWordWrap(True)
        self.current_response_label.setMaximumHeight(68)
        self.current_response_label.setStyleSheet(
            "color: #F4FAFF; font-size: 12px; border: none; background: transparent;"
        )
        hide_banner_btn = QPushButton("×")
        hide_banner_btn.setFixedSize(22, 22)
        hide_banner_btn.setStyleSheet(
            "border: none; background: transparent; color: #9BE8FF; font-weight: 800; padding: 0;"
        )
        hide_banner_btn.clicked.connect(lambda: self.response_banner.setVisible(False))
        rb_lay.addWidget(self.current_response_label, 1)
        rb_lay.addWidget(hide_banner_btn, 0, Qt.AlignTop)
        self.response_banner.setVisible(False)
        holo_lay.addWidget(self.response_banner)

        self.center_stack.addWidget(holo_page)

        # Page 1: Scrollable Conversation Feed (kept for quick transcript viewing if toggled)
        feed_page = QWidget()
        feed_page.setStyleSheet("background: transparent;")
        fp_lay = QVBoxLayout(feed_page)
        fp_lay.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(
            "QScrollArea { border: 1px solid rgba(0, 217, 255, 0.35); border-radius: 12px; "
            "background: rgba(3, 12, 26, 0.85); }"
        )
        self.feed_container = QWidget()
        self.feed_container.setStyleSheet("background: transparent;")
        self.feed_layout = QVBoxLayout(self.feed_container)
        self.feed_layout.setContentsMargins(10, 10, 10, 10)
        self.feed_layout.setSpacing(8)
        self.feed_layout.addStretch(1)
        self.scroll.setWidget(self.feed_container)
        fp_lay.addWidget(self.scroll, 1)
        self.center_stack.addWidget(feed_page)

        center_col.addWidget(self.center_stack, 1)

        # Permanent LIVE Screen Vision status strip above Command Bar (only visible when sharing/paused)
        self.vision_live_bar = QFrame()
        self.vision_live_bar.setFixedHeight(30)
        self.vision_live_bar.setStyleSheet(
            "QFrame { background-color: rgba(4, 15, 32, 0.90); "
            "border: 1.2px solid rgba(0, 217, 255, 0.60); border-radius: 15px; }"
        )
        vl_lay = QHBoxLayout(self.vision_live_bar)
        vl_lay.setContentsMargins(12, 2, 10, 2)
        vl_lay.setSpacing(8)
        self.vision_badge_lbl = QLabel("● LIVE VISION")
        self.vision_badge_lbl.setStyleSheet("color: #00D9FF; font-size: 11px; font-weight: 800; background: transparent;")
        self.vision_activity_lbl = QLabel("Waiting for frames...")
        self.vision_activity_lbl.setStyleSheet("color: #C7ECFF; font-size: 11px; background: transparent;")

        self.vision_qual_btn = QPushButton("BALANCED")
        self.vision_qual_btn.setFixedHeight(22)
        self.vision_qual_btn.setCursor(Qt.PointingHandCursor)
        self.vision_qual_btn.setStyleSheet(
            "QPushButton { background: rgba(0,217,255,0.16); border: 1px solid #00D9FF; border-radius: 10px; "
            "color: #98EEFF; font-size: 10px; font-weight: 700; padding: 0 8px; }"
        )
        self.vision_qual_btn.clicked.connect(self._cycle_vision_quality)

        self.vision_pause_btn = QPushButton("Pause")
        self.vision_pause_btn.setFixedHeight(22)
        self.vision_pause_btn.setCursor(Qt.PointingHandCursor)
        self.vision_pause_btn.setStyleSheet(
            "QPushButton { background: rgba(8,123,255,0.22); border: 1px solid #087BFF; border-radius: 10px; "
            "color: #E0F5FF; font-size: 10px; font-weight: 700; padding: 0 8px; }"
        )
        self.vision_pause_btn.clicked.connect(self.vision_pause_toggled.emit)

        self.vision_stop_btn = QPushButton("Stop")
        self.vision_stop_btn.setFixedHeight(22)
        self.vision_stop_btn.setCursor(Qt.PointingHandCursor)
        self.vision_stop_btn.setStyleSheet(
            "QPushButton { background: rgba(255,48,79,0.25); border: 1px solid #FF304F; border-radius: 10px; "
            "color: #FFD6DE; font-size: 10px; font-weight: 800; padding: 0 10px; }"
            "QPushButton:hover { background: #FF304F; color: #FFFFFF; }"
        )
        self.vision_stop_btn.clicked.connect(self.vision_stop_requested.emit)

        vl_lay.addWidget(self.vision_badge_lbl)
        vl_lay.addWidget(self.vision_activity_lbl, 1)
        vl_lay.addWidget(self.vision_qual_btn)
        vl_lay.addWidget(self.vision_pause_btn)
        vl_lay.addWidget(self.vision_stop_btn)
        self.vision_live_bar.setVisible(False)
        center_col.addWidget(self.vision_live_bar)

        # Bottom Futuristic Command Bar (order: Mic -> Input -> Vision -> Stop -> Send)
        self.input_pill = _CommandBarPill()
        self.input_pill.setFixedHeight(60)
        self.input_pill.setMinimumWidth(460)
        self.input_pill.setMaximumWidth(740)
        p_lay = QHBoxLayout(self.input_pill)
        p_lay.setContentsMargins(14, 6, 16, 6)
        p_lay.setSpacing(10)

        self.mic_btn = _MicOrbButton()
        self.mic_btn.clicked.connect(self.mic_toggled.emit)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Awaiting orders... How can I help you?")
        self.input_box.setStyleSheet(
            "QLineEdit { background: transparent; border: none; color: #F4FAFF; font-size: 14px; font-weight: 500; }"
        )
        self.input_box.installEventFilter(self)
        self.input_box.returnPressed.connect(self._on_send_clicked)

        self.vision_btn = RocketVisionButton()
        self.vision_btn.clicked.connect(self.vision_toggled.emit)

        self.stop_btn = QPushButton("STOP")
        self.stop_btn.setFixedHeight(32)
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setStyleSheet(
            "QPushButton { background-color: rgba(255, 48, 79, 0.25); color: #FFD6DE; "
            "border: 1.5px solid #FF304F; border-radius: 16px; font-weight: 800; font-size: 11px; padding: 0 12px; }"
            "QPushButton:hover { background-color: #FF304F; color: #FFFFFF; }"
        )
        self.stop_btn.clicked.connect(self.stop_speaking_requested.emit)
        self.stop_btn.setVisible(False)

        self.send_btn = QPushButton()
        self.send_btn.setFixedSize(40, 40)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setIcon(make_tactical_icon("send", "#00D9FF", 20))
        self.send_btn.setToolTip("Send Command (Enter)")
        self.send_btn.setStyleSheet(
            "QPushButton { background-color: rgba(0, 217, 255, 0.14); border: 1.4px solid rgba(0, 217, 255, 0.70); border-radius: 20px; }"
            "QPushButton:hover { background-color: rgba(0, 217, 255, 0.34); border-color: #FFFFFF; }"
        )
        self.send_btn.clicked.connect(self._on_send_clicked)

        p_lay.addWidget(self.mic_btn)
        p_lay.addWidget(self.input_box, 1)
        p_lay.addWidget(self.vision_btn)
        p_lay.addWidget(self.stop_btn)
        p_lay.addWidget(self.send_btn)
        # Attachment preview chip bar (hidden until files/images are attached)
        self.attachment_bar = QFrame()
        self.attachment_bar.setStyleSheet(
            "QFrame { background: rgba(4, 16, 34, 0.85); border: 1px solid rgba(0, 217, 255, 0.45); "
            "border-radius: 10px; }"
        )
        self.attachment_lay = QHBoxLayout(self.attachment_bar)
        self.attachment_lay.setContentsMargins(10, 4, 10, 4)
        self.attachment_lay.setSpacing(6)
        self.attachment_bar.setVisible(False)
        center_col.addWidget(self.attachment_bar)

        self.attach_btn = QPushButton("📎")
        self.attach_btn.setFixedSize(40, 40)
        self.attach_btn.setCursor(Qt.PointingHandCursor)
        self.attach_btn.setToolTip("Attach Image, Document, Audio, or Video (or Drag & Drop / Ctrl+V)")
        self.attach_btn.setStyleSheet(
            "QPushButton { background-color: rgba(0, 217, 255, 0.14); border: 1.4px solid rgba(0, 217, 255, 0.65); "
            "border-radius: 20px; color: #98EEFF; font-size: 16px; }"
            "QPushButton:hover { background-color: rgba(0, 217, 255, 0.34); border-color: #FFFFFF; }"
        )
        self.attach_btn.clicked.connect(self._on_attach_clicked)

        self.input_pill.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        pill_row = QHBoxLayout()
        pill_row.setContentsMargins(0, 0, 0, 0)
        pill_row.setSpacing(8)
        pill_row.addStretch(1)
        pill_row.addWidget(self.attach_btn)
        pill_row.addWidget(self.input_pill, 16)
        pill_row.addStretch(1)
        center_col.addLayout(pill_row)

        stage.addLayout(center_col, 52)

        # RIGHT COLUMN: Panel A (AI Processing Status) + Panel B (System Status) + Panel C (Today)
        right_col = QVBoxLayout()
        right_col.setSpacing(10)
        self.right_container = QWidget()
        self.right_container.setMinimumWidth(235)
        self.right_container.setMaximumWidth(355)
        self.right_container.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        rc_lay = QVBoxLayout(self.right_container)
        rc_lay.setContentsMargins(0, 0, 0, 0)
        rc_lay.setSpacing(10)

        self.ai_status_panel = AIProcessingStatusWidget()
        self.ai_status_panel.setMinimumHeight(168)
        self.system_status_panel = SystemStatusPanel(self.system_ctrl)
        self.system_status_panel.setMinimumHeight(148)
        self.today_panel = TodayTelemetryPanel()
        self.today_panel.setMinimumHeight(138)

        # Backwards-compatible attribute aliases
        self.cpu_val_lbl = self.system_status_panel.cpu_val_lbl
        self.ram_val_lbl = self.system_status_panel.ram_val_lbl
        self.time_lbl = self.today_panel.time_lbl
        self.date_lbl = self.today_panel.date_lbl

        rc_lay.addWidget(self.ai_status_panel, 4)
        rc_lay.addWidget(self.system_status_panel, 4)
        rc_lay.addWidget(self.today_panel, 3)
        right_col.addWidget(self.right_container)
        stage.addLayout(right_col, 24)

        root.addLayout(stage, 1)

    # --- Live Animation & Telemetry Ticks ----------------------------------------

    def _tick_side_panels(self) -> None:
        if not self.isVisible():
            return
        step = 0.09 if self._quality != "low" else 0.14
        self.map_panel.advance_phase(step)
        self.listening_panel.advance_phase(step)
        self.ai_status_panel.advance_phase(step)

    def _refresh_live_panels(self) -> None:
        self.today_panel.refresh_clock()
        data = self.system_status_panel.refresh()
        self.map_panel.update_network_meta(
            bool(data.get("network_online")),
            float(data.get("network_kbps", 0.0)),
        )

    def set_visual_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        self._quality = q
        self.orb.set_quality(q)
        self.input_pill.set_quality(q)
        self.map_panel.set_quality(q)
        self.listening_panel.set_quality(q)
        self.ai_status_panel.set_quality(q)
        if self.isVisible():
            self._hud_anim_timer.start(55 if q != "low" else 110)

    # --- Voice, AI & Vision State Synchronization --------------------------------

    def _cycle_vision_quality(self) -> None:
        order = ("low", "balanced", "high")
        cur = self.vision_qual_btn.text().strip().lower()
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "balanced"
        self.vision_qual_btn.setText(nxt.upper())
        self.vision_quality_changed.emit(nxt)

    def set_vision_state(self, state: str, detail: str = "", quality: str = "balanced") -> None:
        st = (state or VISION_OFF).upper()
        self.vision_btn.set_vision_state(st, detail)
        self.vision_qual_btn.setText((quality or "balanced").upper())
        if st == VISION_ACTIVE:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("● LIVE VISION")
            self.vision_badge_lbl.setStyleSheet("color: #00F5C4; font-size: 11px; font-weight: 800; background: transparent;")
            self.vision_pause_btn.setText("Pause")
            self.vision_activity_lbl.setText(detail or "Screen sharing active")
        elif st == VISION_PAUSED:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("❚❚ VISION PAUSED")
            self.vision_badge_lbl.setStyleSheet("color: #FFB830; font-size: 11px; font-weight: 800; background: transparent;")
            self.vision_pause_btn.setText("Resume")
            self.vision_activity_lbl.setText("Screen capture paused")
        elif st == VISION_ACTIVATING:
            self.vision_live_bar.setVisible(True)
            self.vision_badge_lbl.setText("◌ INITIALIZING...")
            self.vision_activity_lbl.setText(detail or "Starting screen vision...")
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

    def set_audio_level(self, level: float) -> None:
        self.orb.set_audio_level(level)
        self.listening_panel.set_audio_level(level)

    def _on_attach_clicked(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Attach Files for Rocket",
            "",
            "All Supported (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.pdf *.docx *.txt *.md *.csv *.xlsx *.pptx *.json *.py *.mp4 *.avi *.mkv *.mov *.wav *.mp3);;All Files (*)",
        )
        if files:
            self.add_attachments(files)

    def add_attachments(self, paths: list[str]) -> None:
        for p in paths:
            if p and p not in self._pending_attachments:
                self._pending_attachments.append(p)
        self._refresh_attachment_bar()

    def remove_attachment(self, path: str) -> None:
        self._pending_attachments = [p for p in self._pending_attachments if p != path]
        self._refresh_attachment_bar()

    def take_attachments(self) -> list[str]:
        items = list(self._pending_attachments)
        self._pending_attachments.clear()
        self._refresh_attachment_bar()
        return items

    def _refresh_attachment_bar(self) -> None:
        while self.attachment_lay.count():
            item = self.attachment_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self._pending_attachments:
            self.attachment_bar.setVisible(False)
            return
        for p in self._pending_attachments:
            chip = QPushButton(f"{Path(p).name}  ×")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setStyleSheet(
                "QPushButton { background: rgba(0, 217, 255, 0.16); border: 1px solid rgba(0, 217, 255, 0.55); "
                "border-radius: 8px; color: #E8F6FF; font-size: 11px; padding: 2px 8px; }"
                "QPushButton:hover { background: rgba(255, 48, 79, 0.35); border-color: #FF304F; }"
            )
            chip.clicked.connect(lambda _=False, fp=p: self.remove_attachment(fp))
            self.attachment_lay.addWidget(chip)
        self.attachment_lay.addStretch(1)
        self.attachment_bar.setVisible(True)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.input_box and event.type() == QEvent.Type.KeyPress:
            if (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and event.key() == Qt.Key.Key_V:
                cb = QApplication.clipboard()
                md = cb.mimeData()
                if md is not None and md.hasImage():
                    qimg = cb.image()
                    if not qimg.isNull():
                        tmp_path = Path(tempfile.gettempdir()) / f"rocket_paste_{int(time.time() * 1000)}.png"
                        qimg.save(str(tmp_path), "PNG")
                        self.add_attachments([str(tmp_path)])
                        return True
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        urls = event.mimeData().urls()
        paths = [u.toLocalFile() for u in urls if u.isLocalFile()]
        if paths:
            self.add_attachments(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def _on_send_clicked(self) -> None:
        text = self.input_box.text().strip()
        if not text and not self._pending_attachments:
            return
        if not text and self._pending_attachments:
            text = "Analyze the attached file(s)."
        self.input_box.clear()
        self.send_requested.emit(text)

    def set_status(self, state: str, detail: str = "") -> None:
        self.status_label.setText(f"{state} — {detail}" if detail else state)
        self.orb.set_state(state)
        self.input_pill.set_state(state)

        # Synchronize Left Listening Panel + Right AI Processing Status Panel
        if state == "Listening":
            self.listening_panel.set_mode("LISTENING", detail or "Listening for commands...")
            self.ai_status_panel.set_processing_state("ANALYZING")
        elif state == "Thinking":
            self.listening_panel.set_mode("PROCESSING", detail or "Analyzing request...")
            self.ai_status_panel.set_processing_state("PROCESSING")
        elif state == "Executing":
            self.listening_panel.set_mode("PROCESSING", detail or "Executing command...")
            self.ai_status_panel.set_processing_state("ADAPTING")
        elif state == "Speaking":
            self.listening_panel.set_mode("SPEAKING", "Rocket responding...")
            self.ai_status_panel.set_processing_state("READY")
        elif state == "Error":
            self.listening_panel.set_mode("ERROR", detail or "Error occurred")
            self.ai_status_panel.set_processing_state("ANALYZING")
        elif state == "Success":
            self.listening_panel.set_mode("IDLE", detail or "Command completed")
            self.ai_status_panel.set_processing_state("LEARNING")
        else:
            self.listening_panel.set_mode("IDLE", detail or ("Mic listening" if self._listening else "Standby"))
            self.ai_status_panel.set_processing_state("READY")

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
        if listening:
            self.listening_panel.set_mode("LISTENING", "Continuous microphone active")
        elif not self._busy and not self._speaking:
            self.listening_panel.set_mode("IDLE", "Microphone standby")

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
        hdr = QLabel("YOU" if is_user else "RACCOON AI")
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
            row.addWidget(bubble, 0)
        else:
            row.addWidget(bubble, 0)
            row.addStretch(1)
        self.feed_layout.insertLayout(max(0, self.feed_layout.count() - 1), row)
