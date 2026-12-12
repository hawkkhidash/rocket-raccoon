"""Main PySide6 desktop window orchestrating Rocket Raccoon UI, AI brain, voice, and tools."""

from __future__ import annotations

import math
import threading

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, QSize, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QKeySequence, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.ai_engine import AIEngine, AIResponse
from core.config import ConfigManager
from core.conversation import ConversationManager
from core.memory import MemoryStore
from core.personality import PersonalityEngine
from core.vision_service import RocketVisionService, VISION_ACTIVE, VISION_PAUSED
from tools.registry import ToolRegistry
from ui.automation_view import AutomationToolsView
from ui.chat_history_view import ChatHistoryView
from ui.chat_widget import HomeChatWidget
from ui.confirm_dialog import ConfirmationBridge
from ui.file_manager_view import FileManagerView
from ui.hud_widgets import (
    GoatNavButton,
    GoatSidebarFrame,
    GoatWindowControlsFrame,
    HexOnlineBadge,
    make_hud_icon,
)
from ui.pc_info_view import PCInfoView
from ui.settings_window import SettingsView
from ui.styles import build_stylesheet, get_palette
from ui.vision_dialog import VisionPermissionDialog
from voice.microphone import get_default_input_device
from voice.speech_to_text import MIC_OFF_PHRASES, SpeechToTextEngine, is_stop_command
from voice.text_to_speech import TextToSpeechEngine
from voice.wake_word import WakeWordListener


class _VoiceBridge(QObject):
    """Marshals background voice callbacks onto the Qt GUI thread."""

    partial_text = Signal(str)
    final_text = Signal(str)
    interrupt_requested = Signal(str)
    barge_in_speech = Signal(str)
    speech_viseme = Signal(float, float, float, float, float)
    stt_unclear = Signal(str)
    audio_level = Signal(float)
    stt_error = Signal(str)
    stt_stopped = Signal()
    speaking_changed = Signal(bool)
    wake_detected = Signal()
    wake_status = Signal(str)


class _VisionBridge(QObject):
    """Marshals background Rocket Vision capture callbacks onto the Qt GUI thread."""

    state_changed = Signal(str, str)
    frame_updated = Signal(object)
    screen_event = Signal(str)


class _AIWorker(QThread):
    status_update = Signal(str)
    finished_response = Signal(object)

    def __init__(self, ai: AIEngine, text: str, is_screen_look: bool = False) -> None:
        super().__init__()
        self.ai = ai
        self.text = text
        self.is_screen_look = is_screen_look
        self.cancel_event = threading.Event()
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True
        self.cancel_event.set()

    def run(self) -> None:
        if self.is_screen_look:
            resp = self.ai.analyze_screen(self.text or "What is on my screen right now?")
        else:
            resp = self.ai.process_message(
                self.text,
                status_callback=lambda s: self.status_update.emit(s),
                cancel_event=self.cancel_event,
            )
        if not self.cancelled and not self.cancel_event.is_set():
            self.finished_response.emit(resp)


class _StartupHealthWorker(QThread):
    completed = Signal(bool, str)

    def __init__(self, ai: AIEngine) -> None:
        super().__init__()
        self.ai = ai

    def run(self) -> None:
        self.ai.check_connection()
        self.completed.emit(self.ai.last_connection_ok, self.ai.last_status_message)


class _GoatStageBackdrop(QFrame):
    """Paints deep cobalt-blue & fiery crimson contrast lighting, glossy wet floor, and multi-pass AI podium (cached)."""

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
            self._cached_bg = self._render_static_backdrop(self.width(), self.height(), dpr, self._quality)
            self._cached_key = key

        painter = QPainter(self)
        clip = event.rect()
        src = QRectF(clip.x() * dpr, clip.y() * dpr, clip.width() * dpr, clip.height() * dpr)
        painter.drawPixmap(QRectF(clip), self._cached_bg, src)

    @staticmethod
    def _render_static_backdrop(width: int, height: int, dpr: float, quality: str = "balanced") -> QPixmap:
        pix = QPixmap(max(1, int(round(width * dpr))), max(1, int(round(height * dpr))))
        pix.setDevicePixelRatio(dpr)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(width), float(height)
        bounds = QRectF(0, 0, w, h)

        # Ultra-deep pitch-black obsidian backdrop for dramatic neon contrast
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#010206"))
        bg.setColorAt(0.5, QColor("#02050D"))
        bg.setColorAt(1.0, QColor("#010205"))
        p.fillRect(bounds, bg)

        # High-contrast fiery crimson (left) & deep cobalt-blue/cyan (right) atmospheric blooms
        l_glow = QRadialGradient(QPointF(w * 0.25, h * 0.43), w * 0.42)
        l_glow.setColorAt(0.0, QColor(255, 10, 34, 88))
        l_glow.setColorAt(0.45, QColor(200, 8, 28, 34))
        l_glow.setColorAt(1.0, QColor(200, 8, 28, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(l_glow)
        p.drawRect(bounds)

        r_glow = QRadialGradient(QPointF(w * 0.75, h * 0.43), w * 0.42)
        r_glow.setColorAt(0.0, QColor(0, 120, 255, 86))
        r_glow.setColorAt(0.45, QColor(0, 195, 255, 32))
        r_glow.setColorAt(1.0, QColor(0, 195, 255, 0))
        p.setBrush(r_glow)
        p.drawRect(bounds)

        # Upper corner sharp cyber light streaks
        for x0, x1, col, lw in [
            (0.04, 0.15, QColor(255, 20, 48, 70), 2.4),
            (0.09, 0.19, QColor(255, 20, 48, 38), 1.6),
            (0.86, 0.75, QColor(0, 195, 255, 65), 2.4),
            (0.92, 0.82, QColor(0, 140, 255, 36), 1.6),
        ]:
            p.setPen(QPen(col, lw))
            p.drawLine(QPointF(w * x0, 0), QPointF(w * x1, h * 0.17))

        # --- Red-Marked Lower AI Podium & Glossy Reflective Floor Stage (y = 70%..100%) ---
        floor_top = h * 0.70
        floor_y = h * 0.855
        cx = w * 0.50

        floor_bg = QLinearGradient(0, floor_top, 0, h)
        floor_bg.setColorAt(0.0, QColor(1, 3, 8, 0))
        floor_bg.setColorAt(0.28, QColor(2, 6, 16, 200))
        floor_bg.setColorAt(0.68, QColor(4, 9, 22, 240))
        floor_bg.setColorAt(1.0, QColor(1, 2, 5, 254))
        p.setPen(Qt.NoPen)
        p.setBrush(floor_bg)
        p.drawRect(0, int(floor_top), int(w), int(h - floor_top))

        # Receding subtle radial floor perspective grid lines
        for ang_deg in range(-75, 80, 15):
            rad = math.radians(ang_deg)
            x_end = cx + math.sin(rad) * w * 0.65
            y_end = h
            grid_g = QLinearGradient(cx, h * 0.76, x_end, y_end)
            grid_g.setColorAt(0.0, QColor(0, 220, 255, 45))
            grid_g.setColorAt(0.5, QColor(255, 32, 60, 25))
            grid_g.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(QPen(grid_g, 1.0))
            p.drawLine(QPointF(cx, h * 0.76), QPointF(x_end, y_end))

        # Additive photographic long-exposure light effects on floor & AI podium
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        p.setPen(Qt.NoPen)

        # Deep blue & fiery crimson wet-floor reflection pools
        for rx_off, ry_off, rx_s, ry_s, col in [
            (-0.26, 0.02, 0.18, 0.08, QColor(0, 130, 255, 90)),
            (0.26, 0.02, 0.18, 0.08, QColor(0, 165, 255, 95)),
            (-0.15, 0.05, 0.16, 0.07, QColor(255, 16, 42, 115)),
            (0.15, 0.05, 0.16, 0.07, QColor(255, 16, 42, 100)),
            (-0.18, 0.095, 0.14, 0.055, QColor(255, 22, 48, 125)),  # Left under pill
            (0.18, 0.095, 0.14, 0.055, QColor(255, 22, 48, 120)),   # Right under pill
            (0.0, 0.095, 0.22, 0.048, QColor(0, 175, 255, 85)),    # Cyan center sheen under pill
        ]:
            pg = QRadialGradient(QPointF(cx + w * rx_off, floor_y + h * ry_off), w * rx_s)
            pg.setColorAt(0.0, col)
            c0 = QColor(col)
            c0.setAlpha(0)
            pg.setColorAt(1.0, c0)
            p.setBrush(pg)
            p.drawEllipse(QPointF(cx + w * rx_off, floor_y + h * ry_off), w * rx_s, h * ry_s)

        # Multi-pass NEON floor podium rings (base full ring + bright long-exposure arc hotspots)
        p.setBrush(Qt.NoBrush)
        ring_specs = [
            (0.45, 0.112, QColor(0, 130, 255), QColor(140, 235, 255), 1.3, 45),
            (0.39, 0.096, QColor(0, 175, 255), QColor(215, 250, 255), 2.8, 175),
            (0.34, 0.082, QColor(255, 16, 42), QColor(255, 210, 218), 2.8, 195),
            (0.27, 0.062, QColor(0, 210, 255), QColor(235, 252, 255), 2.6, 210),
            (0.20, 0.044, QColor(255, 22, 48), QColor(255, 225, 232), 2.6, 225),
            (0.13, 0.028, QColor(0, 235, 255), QColor(245, 255, 255), 2.2, 235),
        ]
        for rx_f, ry_f, neon_c, core_c, lw, alpha in ring_specs:
            r_rect = QRectF(cx - w * rx_f, floor_y - h * ry_f, w * rx_f * 2.0, h * ry_f * 2.0)
            bloom_c = QColor(neon_c)
            bloom_c.setAlpha(min(95, alpha // 2))
            p.setPen(QPen(bloom_c, lw * 4.5))
            p.drawEllipse(r_rect)
            tube_c = QColor(neon_c)
            tube_c.setAlpha(alpha)
            p.setPen(QPen(tube_c, lw))
            p.drawEllipse(r_rect)
            if lw >= 2.2:
                fil_c = QColor(core_c)
                fil_c.setAlpha(int(alpha * 0.85))
                p.setPen(QPen(fil_c, 0.95))
                p.drawEllipse(r_rect)

        # Long-exposure front-curve arc hotspots on floor rings (bright cyan & crimson flares)
        floor_arc_flares = [] if quality == "low" else [
            (0.39, 0.096, 195, 42, QColor(0, 210, 255)),
            (0.39, 0.096, 305, 42, QColor(0, 210, 255)),
            (0.34, 0.082, 215, 52, QColor(255, 28, 56)),
            (0.34, 0.082, 278, 48, QColor(255, 28, 56)),
            (0.27, 0.062, 185, 38, QColor(0, 235, 255)),
            (0.27, 0.062, 318, 38, QColor(0, 235, 255)),
        ]
        if quality == "high":
            # Rising holographic light pillars / floor reflections beneath voice bar in High quality
            for bx_off, bcol in [(-0.22, QColor(255, 24, 52, 42)), (0.22, QColor(0, 210, 255, 42)), (0.0, QColor(0, 230, 255, 55))]:
                bx = cx + w * bx_off
                beam_g = QLinearGradient(bx, floor_y + h * 0.04, bx, floor_top - h * 0.04)
                beam_g.setColorAt(0.0, bcol)
                beam_g.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(beam_g)
                p.drawPolygon(
                    QPolygonF([
                        QPointF(bx - w * 0.03, floor_y + h * 0.04),
                        QPointF(bx + w * 0.03, floor_y + h * 0.04),
                        QPointF(bx + w * 0.07, floor_top - h * 0.04),
                        QPointF(bx - w * 0.07, floor_top - h * 0.04),
                    ])
                )
            p.setBrush(Qt.NoBrush)
        for rx_f, ry_f, start_d, span_d, fc in floor_arc_flares:
            arc_r = QRectF(cx - w * rx_f, floor_y - h * ry_f, w * rx_f * 2.0, h * ry_f * 2.0)
            f_bloom = QColor(fc)
            f_bloom.setAlpha(110)
            p.setPen(QPen(f_bloom, 12.0, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc_r, start_d * 16, span_d * 16)
            p.setPen(QPen(QColor(245, 252, 255, 225), 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(arc_r, (start_d + span_d // 4) * 16, (span_d // 2) * 16)

        # Raised central AI Emitter Podium Pedestal + horizontal anamorphic lens flare streak
        ped_y = h * 0.778
        p.setBrush(QColor(6, 12, 26, 200))
        p.setPen(QPen(QColor(0, 230, 255, 235), 2.2))
        p.drawEllipse(QPointF(cx, ped_y), w * 0.095, h * 0.024)
        p.setPen(QPen(QColor(255, 24, 52, 245), 2.4))
        p.drawEllipse(QPointF(cx, ped_y - 2.0), w * 0.068, h * 0.017)

        # White-hot AI Podium Core Emitter + horizontal anamorphic laser streak
        hot = QRadialGradient(QPointF(cx, ped_y - 3.0), w * 0.095)
        hot.setColorAt(0.0, QColor(255, 255, 255, 255))
        hot.setColorAt(0.20, QColor(255, 45, 75, 235))
        hot.setColorAt(0.55, QColor(0, 210, 255, 145))
        hot.setColorAt(1.0, QColor(0, 210, 255, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(hot)
        p.drawEllipse(QPointF(cx, ped_y - 3.0), w * 0.095, h * 0.026)

        flare_line = QLinearGradient(cx - w * 0.22, ped_y - 2.0, cx + w * 0.22, ped_y - 2.0)
        flare_line.setColorAt(0.0, QColor(255, 40, 70, 0))
        flare_line.setColorAt(0.35, QColor(255, 60, 90, 140))
        flare_line.setColorAt(0.50, QColor(255, 255, 255, 240))
        flare_line.setColorAt(0.65, QColor(0, 230, 255, 140))
        flare_line.setColorAt(1.0, QColor(0, 230, 255, 0))
        p.setPen(QPen(flare_line, 2.2))
        p.drawLine(QPointF(cx - w * 0.22, ped_y - 2.0), QPointF(cx + w * 0.22, ped_y - 2.0))

        # Scattered glowing red & electric-blue floor micro-sparks around podium
        p.setPen(Qt.NoPen)
        floor_sparks = [
            (0.21, 0.90, "#00EAFF", 2.2),
            (0.25, 0.94, "#FF2440", 2.4),
            (0.28, 0.83, "#FF2440", 2.0),
            (0.33, 0.95, "#FF3850", 2.4),
            (0.37, 0.81, "#60D8FF", 1.8),
            (0.43, 0.96, "#FFFFFF", 2.0),
            (0.57, 0.96, "#FF3850", 2.0),
            (0.62, 0.81, "#00EAFF", 1.9),
            (0.67, 0.94, "#00B8FF", 2.4),
            (0.72, 0.84, "#FF2440", 2.0),
            (0.76, 0.92, "#00EAFF", 2.2),
            (0.81, 0.95, "#00B8FF", 1.8),
            (0.16, 0.95, "#FF2440", 1.8),
        ]
        for fx, fy, fcol, fr in floor_sparks:
            p.setBrush(QColor(fcol))
            p.drawEllipse(QPointF(w * fx, h * fy), fr, fr * 0.78)

        p.restore()

        # Outer window neon border
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 215, 255, 175), 1.5))
        p.drawRect(1, 1, int(w) - 2, int(h) - 2)
        p.end()
        return pix


class RocketMainWindow(QMainWindow):
    """Complete Rocket Raccoon desktop window."""

    def __init__(
        self,
        config: ConfigManager,
        memory: MemoryStore,
        conversation: ConversationManager,
        personality: PersonalityEngine,
        tools: ToolRegistry,
        ai_engine: AIEngine,
        tts: TextToSpeechEngine,
        stt: SpeechToTextEngine,
        wake_listener: WakeWordListener,
        vision_service: RocketVisionService | None = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.memory = memory
        self.conversation = conversation
        self.personality = personality
        self.tools = tools
        self.ai_engine = ai_engine
        self.tts = tts
        self.stt = stt
        self.wake_listener = wake_listener
        self.vision_service = vision_service or RocketVisionService(config, tools)
        if getattr(self.ai_engine, "vision_service", None) is None:
            self.ai_engine.set_vision_service(self.vision_service)

        self._drag_pos: QPoint | None = None
        self._worker: _AIWorker | None = None
        self._detached_workers: list[_AIWorker] = []
        self._health_worker: _StartupHealthWorker | None = None

        self.setWindowTitle("ROCKET RACCOON — G.O.A.T Desktop AI")
        self.tools.windows.set_self_hwnd(int(self.winId()))
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.resize(1280, 720)
        self.setMinimumSize(1024, 576)

        icon_path = self.config.bundle_root / "ui" / "assets" / "rocket_icon.svg"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        # Thread-safe UI confirmation bridge for sensitive tool actions
        self.confirm_bridge = ConfirmationBridge(self)
        self.tools.guard.set_confirm_callback(self.confirm_bridge.ask_user)

        # Voice & Vision bridges
        self.voice_bridge = _VoiceBridge(self)
        self.vision_bridge = _VisionBridge(self)

        self._build_ui()
        self._wire_voice_signals()
        self._wire_vision_signals()
        self.apply_theme(self.config.settings.theme)
        self.apply_visual_quality(getattr(self.config.settings, "visual_quality", "balanced"))
        self._load_initial_conversation()
        self._refresh_footer_and_header()
        QTimer.singleShot(1200, self._sync_wake_word)
        self._sync_wake_word()

    # --- UI Construction ---------------------------------------------------------

    def _build_ui(self) -> None:
        self.stage_backdrop = _GoatStageBackdrop()
        shell = self.stage_backdrop
        shell.setObjectName("MainShell")
        self.setCentralWidget(shell)

        outer = QVBoxLayout(shell)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # A. G.O.A.T Header Bar (nothing more, nothing less)
        self.header_bar = QFrame()
        self.header_bar.setObjectName("HeaderBar")
        self.header_bar.setFixedHeight(58)
        self.header_bar.setStyleSheet("QFrame#HeaderBar { background: transparent; border: none; }")
        h_lay = QHBoxLayout(self.header_bar)
        h_lay.setContentsMargins(20, 10, 18, 2)
        h_lay.setSpacing(10)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(3)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setFixedSize(40, 40)
        logo_lbl.setStyleSheet("background: transparent;")
        logo_png = self.config.bundle_root / "ui" / "assets" / "rocket_logo.png"
        if logo_png.exists():
            logo_lbl.setPixmap(
                QPixmap(str(logo_png)).scaled(40, 40, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )

        title_lbl = QLabel("G.O.A.T")
        title_lbl.setStyleSheet(
            "color: #F4F8FF; font-size: 22px; font-weight: 900; font-style: italic; "
            "letter-spacing: 2.5px; background: transparent;"
        )
        slash1 = QLabel("//")
        slash1.setStyleSheet(
            "color: #FF243C; font-size: 17px; font-weight: 900; font-style: italic; background: transparent;"
        )
        slash2 = QLabel("/")
        slash2.setStyleSheet(
            "color: #00E5FF; font-size: 17px; font-weight: 900; font-style: italic; background: transparent;"
        )
        brand_row.addWidget(logo_lbl)
        brand_row.addWidget(title_lbl)
        brand_row.addWidget(slash1)
        brand_row.addWidget(slash2)

        laser_line = QFrame()
        laser_line.setFixedHeight(2)
        laser_line.setFixedWidth(250)
        laser_line.setStyleSheet(
            "background-color: qlineargradient(x1:0,y1:0,x2:1,y2:0, "
            "stop:0 #FF243C, stop:0.65 #FF3048, stop:0.9 #00E5FF, stop:1 rgba(0,229,255,0)); border: none;"
        )
        brand_col.addLayout(brand_row)
        brand_col.addWidget(laser_line)

        self.online_badge = HexOnlineBadge("● OFFLINE")

        # Permanent header LIVE indicator when Rocket Vision is sharing/paused (visible on every page)
        self.header_vision_pill = QPushButton("● LIVE VISION  ✕")
        self.header_vision_pill.setToolTip("Rocket Vision is sharing your screen — Click to stop immediately")
        self.header_vision_pill.setFixedHeight(26)
        self.header_vision_pill.setStyleSheet(
            "QPushButton { background-color: rgba(255, 28, 52, 0.24); color: #FF8A9A; "
            "border: 1.5px solid #FF2A4B; border-radius: 13px; padding: 2px 12px; "
            "font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; }"
            "QPushButton:hover { background-color: #FF243C; color: #FFFFFF; }"
        )
        self.header_vision_pill.setVisible(False)
        self.header_vision_pill.clicked.connect(self._stop_rocket_vision)

        # Chamfered top-right window control HUD group
        win_box = GoatWindowControlsFrame()
        win_box.setFixedSize(124, 34)
        wb_lay = QHBoxLayout(win_box)
        wb_lay.setContentsMargins(10, 3, 10, 3)
        wb_lay.setSpacing(2)

        min_btn = QPushButton("—")
        min_btn.setObjectName("WindowControl")
        min_btn.setStyleSheet("border: none; background: transparent; color: #C7D7EE; font-weight: 700;")
        min_btn.clicked.connect(self.showMinimized)

        sep1 = QFrame()
        sep1.setFixedWidth(1)
        sep1.setStyleSheet("background: rgba(0, 229, 255, 0.35); border: none;")

        max_btn = QPushButton("□")
        max_btn.setObjectName("WindowControl")
        max_btn.setStyleSheet("border: none; background: transparent; color: #C7D7EE; font-weight: 700;")
        max_btn.clicked.connect(self._toggle_maximize)

        sep2 = QFrame()
        sep2.setFixedWidth(1)
        sep2.setStyleSheet("background: rgba(0, 229, 255, 0.35); border: none;")

        close_btn = QPushButton("✕")
        close_btn.setObjectName("WindowClose")
        close_btn.setStyleSheet("border: none; background: transparent; color: #C7D7EE; font-weight: 700;")
        close_btn.clicked.connect(self.close)

        wb_lay.addWidget(min_btn, 1)
        wb_lay.addWidget(sep1)
        wb_lay.addWidget(max_btn, 1)
        wb_lay.addWidget(sep2)
        wb_lay.addWidget(close_btn, 1)

        h_lay.addLayout(brand_col)
        h_lay.addStretch(1)
        h_lay.addWidget(self.online_badge)
        h_lay.addWidget(self.header_vision_pill)
        h_lay.addStretch(1)
        h_lay.addWidget(win_box)
        outer.addWidget(self.header_bar)

        # Middle: Floating Angled HUD Sidebar + Center Stacked Views
        body = QHBoxLayout()
        body.setContentsMargins(20, 14, 18, 10)
        body.setSpacing(8)

        # D. Left Floating Angled HUD Sidebar (compactly wrapped around 7 evenly spaced items)
        sidebar_col = QVBoxLayout()
        sidebar_col.setContentsMargins(0, 0, 0, 34)
        sidebar_col.addStretch(1)
        sidebar = GoatSidebarFrame()
        sidebar.setFixedWidth(212)
        s_lay = QVBoxLayout(sidebar)
        s_lay.setContentsMargins(14, 24, 16, 22)
        s_lay.setSpacing(7)

        self._nav_buttons: list[QPushButton] = []
        nav_items = [
            ("home", "Home", 0),
            ("commands", "Commands", 1),
            ("files", "Files", 2),
            ("apps", "Apps", 3),
            ("system", "System", 4),
            ("settings", "Settings", 5),
        ]
        for icon_kind, label, page_idx in nav_items:
            btn = GoatNavButton(label, icon_kind, is_roast=False)
            btn.setProperty("active", "true" if page_idx == 0 else "false")
            btn.clicked.connect(lambda _c=False, i=page_idx: self._switch_page(i))
            s_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        self._roast_mode = False
        self.roast_btn = GoatNavButton("Roast", "roast", is_roast=True)
        self.roast_btn.setProperty("active", "false")
        self.roast_btn.setToolTip("Toggle Roast Mode (Blue = Off, Red = Active Roasting)")
        self.roast_btn.clicked.connect(self._trigger_roast_mode)
        s_lay.addWidget(self.roast_btn)
        sidebar_col.addWidget(sidebar)
        sidebar_col.addStretch(1)
        body.addLayout(sidebar_col)

        # B/C. Center Stacked Views
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("background: transparent;")
        self.home_view = HomeChatWidget(self.tools.system)
        self.history_view = ChatHistoryView(self.conversation, self.memory)
        self.files_view = FileManagerView(self.tools.files, self.tools.guard)
        self.auto_view = AutomationToolsView(self.tools, self.memory)
        self.pc_view = PCInfoView(self.tools.system)
        self.settings_view = SettingsView(
            self.config,
            self.memory,
            self.conversation,
            self.ai_engine,
            self.tts,
            self.stt,
        )

        self.stack.addWidget(self.home_view)      # 0 Home
        self.stack.addWidget(self.history_view)   # 1 Commands / History
        self.stack.addWidget(self.files_view)     # 2 Files
        self.stack.addWidget(self.auto_view)      # 3 Apps / Automation
        self.stack.addWidget(self.pc_view)        # 4 System
        self.stack.addWidget(self.settings_view)  # 5 Settings
        body.addWidget(self.stack, 1)

        outer.addLayout(body, 1)

        # Hidden status holders for internal state / tooltips (no bottom clutter bar)
        self.footer_mic = QLabel("")
        self.footer_ai = QLabel("")
        self.footer_model = QLabel("")

        # Wire Signals
        self.home_view.send_requested.connect(self._send_user_message)
        self.home_view.mic_toggled.connect(self._toggle_mic_listening)
        self.home_view.stop_speaking_requested.connect(self._interrupt_rocket)
        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._esc_shortcut.activated.connect(self._interrupt_rocket)
        self.home_view.screen_look_requested.connect(self._trigger_screen_look)
        self.home_view.vision_toggled.connect(self._toggle_rocket_vision)
        self.home_view.vision_pause_toggled.connect(self._toggle_vision_pause)
        self.home_view.vision_stop_requested.connect(self._stop_rocket_vision)
        self.home_view.vision_quality_changed.connect(self._on_vision_quality_changed)
        self.home_view.open_apps_requested.connect(lambda: self._switch_page(3))
        self.home_view.open_files_requested.connect(lambda: self._switch_page(2))
        self.home_view.game_mode_requested.connect(self._trigger_game_mode)

        self.auto_view.screen_look_requested.connect(self._trigger_screen_look)

        self.history_view.conversation_selected.connect(self._load_conversation_id)
        self.history_view.new_conversation_requested.connect(self._start_new_chat)

        self.settings_view.settings_applied.connect(self._on_settings_applied)
        self.settings_view.theme_changed.connect(self.apply_theme)
        self.settings_view.visual_quality_changed.connect(self.apply_visual_quality)
        self.settings_view.history_cleared.connect(self._load_initial_conversation)

    # --- Frameless Window Drag & Maximize ----------------------------------------

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.header_bar.geometry().contains(event.position().toPoint()):
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.tools.windows.set_self_hwnd(int(self.winId()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton and not self.isMaximized():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None

    # --- Navigation & Theme ------------------------------------------------------

    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", "true" if i == index else "false")
            btn.update()

    def apply_theme(self, theme_name: str) -> None:
        self.setStyleSheet(build_stylesheet(theme_name))
        pal = get_palette(theme_name)
        self.home_view.orb.set_theme_colors(pal["accent_primary"], pal["accent_secondary"])

    def apply_visual_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        self.stage_backdrop.set_quality(q)
        self.home_view.set_visual_quality(q)

    def _on_settings_applied(self) -> None:
        self._refresh_footer_and_header()
        self.files_view.refresh_directory()
        self._sync_wake_word()

    def _refresh_footer_and_header(self) -> None:
        online = self.config.has_api_credentials() and self.ai_engine.last_connection_ok
        if online:
            self.online_badge.set_online_state("● ONLINE", True)
            self.footer_ai.setText(f"AI: Connected ({self.config.settings.api_provider})")
        elif self.config.has_api_credentials():
            self.online_badge.set_online_state("● API ERROR", False)
            self.footer_ai.setText(f"AI: {self.ai_engine.last_status_message}")
        else:
            self.online_badge.set_online_state("● OFFLINE (LOCAL)", False)
            self.footer_ai.setText("AI: Offline (Set API Key in Settings)")

        self.online_badge.setToolTip(
            f"{self.footer_ai.text()} | Model: {self.config.settings.model}"
        )
        self.footer_model.setText(f"Model: {self.config.settings.model}")

        mic_dev = get_default_input_device()
        if mic_dev is None:
            self.footer_mic.setText("Mic: No Input Device")
        elif not self.stt.is_model_available():
            self.footer_mic.setText("Mic: Ready (Install Vosk Model in Settings)")
        elif self.stt.is_listening:
            self.footer_mic.setText("Mic: Listening (Continuous)")
        elif self.config.settings.wake_word_enabled and self.wake_listener.is_running:
            self.footer_mic.setText(f"Mic: Wake-Word ('{self.config.settings.wake_word}')")
        else:
            self.footer_mic.setText(f"Mic: {self.config.settings.mic_device_name}")

    # --- Conversations & AI Turn Execution ---------------------------------------

    def _load_initial_conversation(self) -> None:
        msgs = self.conversation.get_display_messages()
        self.home_view.load_messages(msgs, show_banner=False)

    def _load_conversation_id(self, cid: int) -> None:
        self.conversation.switch_conversation(cid)
        self.home_view.load_messages(self.conversation.get_display_messages())
        self._switch_page(0)

    def _start_new_chat(self) -> None:
        self.conversation.start_new_conversation("New Session")
        self.home_view.load_messages([])
        greeting = self.personality.get_startup_greeting(self.config.has_api_credentials())
        self.home_view.append_message("assistant", greeting)
        self._switch_page(0)

    def _sync_voice_gate(self, suppress_cooldown: bool = False) -> None:
        """Keep STT active in barge-in mode during AI/TTS so new speech or stop commands interrupt immediately."""
        worker_busy = bool(self._worker and self._worker.isRunning() and not self._worker.cancelled)
        speaking = bool(self.tts.is_speaking)
        self.stt.set_barge_in(
            speaking or worker_busy,
            self.tts.current_spoken_text if speaking else "",
            suppress_cooldown=suppress_cooldown,
        )
        self.wake_listener.set_paused(self.stt.is_listening)

    def _cleanup_worker(self, worker: _AIWorker) -> None:
        if worker in self._detached_workers:
            self._detached_workers.remove(worker)
        worker.deleteLater()

    @Slot()
    def _interrupt_rocket(self, reason: str = "", suppress_cooldown: bool = False) -> None:
        """Immediately halt TTS speech and cancel any active AI turn on voice/button/Esc stop."""
        was_active = False
        if self._worker is not None and not self._worker.cancelled:
            self._worker.cancel()
            if self._worker.isRunning():
                self._detached_workers.append(self._worker)
            self._worker = None
            was_active = True
        if self.tts.is_speaking or self.tts.current_spoken_text:
            was_active = True
        scroll_res = self.tools.browser.stop_scrolling()
        if scroll_res.get("was_running"):
            was_active = True
        self.tts.stop()
        self.home_view.set_busy(False)
        self.home_view.set_speaking_ui(False)
        self._sync_voice_gate(suppress_cooldown=suppress_cooldown)
        if self.stt.is_listening:
            self.home_view.set_status("Listening", "Stopped — listening...")
        elif was_active:
            self.home_view.set_status("Idle", "Stopped")
        else:
            self.home_view.set_status("Idle")

    def _send_user_message(self, text: str) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        worker_busy = bool(self._worker and self._worker.isRunning() and not self._worker.cancelled)
        scroll_busy = bool(self.tools.browser._scroll_thread and self.tools.browser._scroll_thread.is_alive())
        if is_stop_command(cleaned) and (self.tts.is_speaking or worker_busy or scroll_busy):
            self._interrupt_rocket("user_stop")
            return
        if cleaned.lower().rstrip(".!?") in MIC_OFF_PHRASES:
            self._interrupt_rocket("mic_off")
            if self.stt.is_listening:
                self.stt.stop_listening()
                self.home_view.set_listening_ui(False)
            return

        if worker_busy and self._worker is not None:
            self._worker.cancel()
            self._detached_workers.append(self._worker)
            self._worker = None

        self._switch_page(0)
        self.tts.stop()
        self.home_view.append_message("user", cleaned)
        self.home_view.set_busy(True)
        self.home_view.set_status("Thinking", "Processing request...")

        worker = _AIWorker(self.ai_engine, cleaned, is_screen_look=False)
        self._worker = worker
        self._sync_voice_gate()
        worker.status_update.connect(lambda s, w=worker: self._on_worker_status(w, s))
        worker.finished_response.connect(lambda resp, w=worker: self._on_ai_response(w, resp))
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_worker_status(self, worker: _AIWorker, status: str) -> None:
        if worker is self._worker and not worker.cancelled:
            self.home_view.set_status("Executing", status)

    def _trigger_roast_mode(self) -> None:
        self._roast_mode = not self._roast_mode
        self.personality.set_roast_mode(self._roast_mode)
        self.roast_btn.setProperty("active", "true" if self._roast_mode else "false")
        self.roast_btn.update()

        if self._roast_mode:
            # Automatically engage continuous listening so user can talk while Rocket roasts them
            if not self.stt.is_listening and self.stt.is_model_available():
                self._toggle_mic_listening()
            self._send_user_message(
                "Roast mode just got turned on! Check my CPU, RAM, and running apps right now, "
                "roast the hell out of me and my PC setup, and dare me to ask my next question."
            )
        else:
            self._interrupt_rocket("roast_off")
            self.home_view.append_message(
                "assistant",
                "Roast mode disengaged. You survived—barely. Back to regular spicy genius mode.",
            )

    def _trigger_game_mode(self) -> None:
        self._send_user_message(
            "Check CPU and RAM usage and tell me which heavy background apps are hogging memory for Game Mode."
        )

    def _trigger_screen_look(self) -> None:
        if self._worker and self._worker.isRunning() and not self._worker.cancelled:
            return
        ans = QMessageBox.question(
            self,
            "Screen Awareness",
            "Capture a one-time screenshot and send it to your configured AI model for inspection?",
        )
        if ans != QMessageBox.Yes:
            return
        self._switch_page(0)
        self.home_view.append_message("user", "Look at my screen and tell me what you see.")
        self.home_view.set_busy(True)
        self.home_view.set_status("Executing", "Capturing & analyzing screen...")

        worker = _AIWorker(
            self.ai_engine,
            "Look at my screen and summarize what's visible or help with anything relevant.",
            is_screen_look=True,
        )
        self._worker = worker
        self._sync_voice_gate()
        worker.finished_response.connect(lambda resp, w=worker: self._on_ai_response(w, resp))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    @Slot(object, object)
    def _on_ai_response(self, worker: _AIWorker, resp: AIResponse) -> None:
        if worker is not self._worker or worker.cancelled or getattr(resp, "cancelled", False):
            return
        self._worker = None
        self.home_view.set_busy(False)
        self.home_view.append_message("assistant", resp.text, tools=resp.used_tools)
        self._refresh_footer_and_header()

        if self.config.settings.tts_enabled and self.tts.is_available and resp.text.strip():
            self.home_view.set_status("Speaking", "Voice output active")
            self.tts.speak(resp.text)
            self._sync_voice_gate()
        elif resp.error:
            self._sync_voice_gate()
            self.home_view.set_status("Error", resp.error[:80])
        else:
            self._sync_voice_gate()
            if self.stt.is_listening:
                self.home_view.set_status("Listening", "Continuous voice active...")
            else:
                self.home_view.set_status("Idle")

        # Handle voice-triggered Rocket Vision start/stop/pause/resume
        v_act = getattr(resp, "vision_action", "")
        if v_act == "start":
            QTimer.singleShot(80, self._start_vision_with_permission)

    # --- Rocket Vision Live Screen Sharing ---------------------------------------

    def _wire_vision_signals(self) -> None:
        self.vision_service.set_callbacks(
            on_state_changed=lambda st, det: self.vision_bridge.state_changed.emit(st, det),
            on_frame_updated=lambda info: self.vision_bridge.frame_updated.emit(info),
            on_screen_event=lambda ev: self.vision_bridge.screen_event.emit(ev),
        )
        self.vision_bridge.state_changed.connect(self._on_vision_state_changed)
        self.vision_bridge.frame_updated.connect(self._on_vision_frame_updated)
        self.vision_bridge.screen_event.connect(self._on_vision_screen_event)

    @Slot()
    def _toggle_rocket_vision(self) -> None:
        if self.vision_service.is_running:
            self._stop_rocket_vision()
        else:
            self._start_vision_with_permission()

    def _start_vision_with_permission(self) -> None:
        if self.vision_service.is_running:
            return
        require_perm = getattr(self.config.settings, "vision_require_permission", True)
        quality = self.vision_service.get_quality()
        if require_perm:
            dlg = VisionPermissionDialog(
                capture=self.tools.screen_capture,
                window_controller=self.tools.windows,
                current_quality=quality,
                parent=self,
            )
            if dlg.exec() != VisionPermissionDialog.Accepted:
                self.vision_service.stop()
                return
            source_id = dlg.selected_source_id
            source_label = dlg.selected_source_label
            self.vision_service.set_quality(dlg.selected_quality)
            granted = True
        else:
            source_id = "monitor:1"
            source_label = "Primary Screen"
            granted = True

        self.vision_service.start(
            source_id=source_id,
            source_label=source_label,
            permission_granted=granted,
        )

    @Slot()
    def _stop_rocket_vision(self) -> None:
        self.vision_service.stop()

    @Slot()
    def _toggle_vision_pause(self) -> None:
        if self.vision_service.state == VISION_ACTIVE:
            self.vision_service.pause()
        elif self.vision_service.state == VISION_PAUSED:
            self.vision_service.resume()

    @Slot(str)
    def _on_vision_quality_changed(self, quality: str) -> None:
        self.vision_service.set_quality(quality)

    @Slot(str, str)
    def _on_vision_state_changed(self, state: str, detail: str) -> None:
        q = self.vision_service.get_quality()
        self.home_view.set_vision_state(state, detail, quality=q)
        if state == VISION_ACTIVE:
            self.header_vision_pill.setText("● LIVE VISION  ✕")
            self.header_vision_pill.setStyleSheet(
                "QPushButton { background-color: rgba(255, 28, 52, 0.24); color: #FF8A9A; "
                "border: 1.5px solid #FF2A4B; border-radius: 13px; padding: 2px 12px; "
                "font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; }"
                "QPushButton:hover { background-color: #FF243C; color: #FFFFFF; }"
            )
            self.header_vision_pill.setVisible(True)
        elif state == VISION_PAUSED:
            self.header_vision_pill.setText("❚❚ VISION PAUSED  ✕")
            self.header_vision_pill.setStyleSheet(
                "QPushButton { background-color: rgba(255, 176, 32, 0.16); color: #FFD07A; "
                "border: 1.5px solid #FFB020; border-radius: 13px; padding: 2px 12px; "
                "font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; }"
                "QPushButton:hover { background-color: #FF243C; color: #FFFFFF; }"
            )
            self.header_vision_pill.setVisible(True)
        elif state == "ACTIVATING":
            self.header_vision_pill.setText("◌ VISION SCANNING...")
            self.header_vision_pill.setVisible(True)
        else:
            self.header_vision_pill.setVisible(False)

    @Slot(object)
    def _on_vision_frame_updated(self, info: object) -> None:
        if not isinstance(info, dict):
            return
        src = str(info.get("source_label") or "")
        win = str(info.get("active_title") or info.get("active_app") or "")
        chg = str(info.get("change_type") or "")
        priv = " • 🔒 Masked" if info.get("is_sensitive") else ""
        label = f"{src}" + (f" • {win[:28]}" if win else "") + (f" ({chg})" if chg not in ("", "steady", "initial") else "") + priv
        self.home_view.set_vision_activity(label)

    @Slot(str)
    def _on_vision_screen_event(self, summary: str) -> None:
        if summary:
            self.home_view.set_vision_activity(summary)

    # --- Voice & Wake-Word Integration -------------------------------------------

    def _wire_voice_signals(self) -> None:
        self.tts.set_speaking_callback(lambda sp: self.voice_bridge.speaking_changed.emit(sp))
        self.tts.set_viseme_callback(
            lambda oy, sx, th, pr, en: self.voice_bridge.speech_viseme.emit(oy, sx, th, pr, en)
        )

        self.voice_bridge.speaking_changed.connect(self._on_speaking_changed)
        self.voice_bridge.speech_viseme.connect(self.home_view.orb.set_speech_viseme)
        self.voice_bridge.partial_text.connect(self._on_partial_voice_text)
        self.voice_bridge.final_text.connect(self._on_voice_final)
        self.voice_bridge.interrupt_requested.connect(self._on_voice_interrupt)
        self.voice_bridge.barge_in_speech.connect(self._on_barge_in_speech)
        self.voice_bridge.stt_unclear.connect(self._on_stt_unclear)
        self.voice_bridge.audio_level.connect(self.home_view.orb.set_audio_level)
        self.voice_bridge.stt_error.connect(self._on_stt_error)
        self.voice_bridge.stt_stopped.connect(self._on_stt_stopped)
        self.voice_bridge.wake_detected.connect(self._on_wake_word_triggered)
        self.voice_bridge.wake_status.connect(lambda s: self.footer_mic.setText(s))

    @Slot(str)
    def _on_partial_voice_text(self, text: str) -> None:
        cleaned = (text or "").strip()
        self.home_view.transcript_preview.setText(f'Hearing: "{cleaned}"' if cleaned else "")
        self.home_view.transcript_preview.setVisible(bool(cleaned))

    @Slot(str)
    def _on_voice_interrupt(self, command: str) -> None:
        self._interrupt_rocket(f"voice:{command}")

    @Slot(str)
    def _on_barge_in_speech(self, partial_text: str) -> None:
        """Stop previous command/TTS mid-sentence as soon as user starts speaking a new command."""
        self._interrupt_rocket(f"barge_speech:{partial_text}", suppress_cooldown=True)
        cleaned = (partial_text or "").strip()
        if cleaned:
            self.home_view.transcript_preview.setText(f'Hearing: "{cleaned}"')
            self.home_view.transcript_preview.setVisible(True)

    @Slot(str)
    def _on_stt_unclear(self, raw_guess: str) -> None:
        """Ask user to repeat when confidence is low instead of running a guessed command."""
        msg = "Didn't quite catch that clearly—mind repeating it, boss?"
        self.home_view.set_status("Listening", "Say that again cleanly...")
        self.home_view.append_message("assistant", msg)
        if self.config.settings.tts_enabled and self.tts.is_available:
            self.tts.speak(msg)

    @Slot(bool)
    def _on_speaking_changed(self, speaking: bool) -> None:
        self.home_view.set_speaking_ui(speaking)
        worker_busy = bool(self._worker and self._worker.isRunning() and not self._worker.cancelled)
        self._sync_voice_gate()
        if speaking:
            self.home_view.set_status("Speaking")
        elif not worker_busy:
            if self.stt.is_listening:
                self.home_view.set_status("Listening", "Continuous voice active...")
            else:
                self.home_view.set_status("Idle")

    def _toggle_mic_listening(self) -> None:
        if self.stt.is_listening:
            self.stt.stop_listening()
            self.home_view.set_listening_ui(False)
            self._sync_voice_gate()
            return

        if not self.stt.is_model_available():
            self.home_view.set_listening_ui(False)
            ans = QMessageBox.question(
                self,
                "Offline Speech Model Required",
                "Voice input uses the lightweight offline Vosk English model (~40MB). "
                "Open Settings > Voice & Speech to download it now?",
            )
            if ans == QMessageBox.Yes:
                self._switch_page(5)
                self.settings_view.tabs.setCurrentIndex(1)
            return

        self.tts.stop()
        self.wake_listener.set_paused(True)
        self.home_view.set_listening_ui(True)
        self.home_view.set_status("Listening", "Continuous voice active...")
        self.footer_mic.setText("Mic: Listening (Continuous)")

        self.stt.start_listening(
            on_partial=lambda t: self.voice_bridge.partial_text.emit(t),
            on_final=lambda t: self.voice_bridge.final_text.emit(t),
            on_level=lambda lv: self.voice_bridge.audio_level.emit(lv),
            on_error=lambda err: self.voice_bridge.stt_error.emit(err),
            on_stopped=lambda: self.voice_bridge.stt_stopped.emit(),
            on_interrupt=lambda cmd: self.voice_bridge.interrupt_requested.emit(cmd),
            on_barge_in_speech=lambda p: self.voice_bridge.barge_in_speech.emit(p),
            on_unclear=lambda raw: self.voice_bridge.stt_unclear.emit(raw),
            continuous=True,
        )
        self._sync_voice_gate()

    @Slot(str)
    def _on_voice_final(self, text: str) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            return
        worker_busy = bool(self._worker and self._worker.isRunning() and not self._worker.cancelled)
        scroll_busy = bool(self.tools.browser._scroll_thread and self.tools.browser._scroll_thread.is_alive())
        if is_stop_command(cleaned) and (self.tts.is_speaking or worker_busy or scroll_busy):
            self._interrupt_rocket("voice_final_stop")
            return
        if is_stop_command(cleaned) and not self.tts.is_speaking and not worker_busy and not scroll_busy:
            self.home_view.set_status("Listening", "Stopped.")
            return
        self._send_user_message(cleaned)

    @Slot(str)
    def _on_stt_error(self, err: str) -> None:
        QMessageBox.warning(self, "Microphone / Speech Error", err)

    @Slot()
    def _on_stt_stopped(self) -> None:
        self.home_view.set_listening_ui(False)
        self.wake_listener.set_paused(False)
        if not self.tts.is_speaking and not (self._worker and self._worker.isRunning()):
            self.home_view.set_status("Idle")
        self._refresh_footer_and_header()

    def _sync_wake_word(self) -> None:
        self.wake_listener.stop()
        if self.config.settings.wake_word_enabled and self.stt.is_model_available():
            self.wake_listener.start(
                on_wake=lambda: self.voice_bridge.wake_detected.emit(),
                on_status=lambda s: self.voice_bridge.wake_status.emit(f"Mic: {s}"),
            )

    @Slot()
    def _on_wake_word_triggered(self) -> None:
        self._interrupt_rocket("wake_word")
        if not self.stt.is_listening:
            self.activateWindow()
            self._toggle_mic_listening()

    # --- Clean Shutdown ----------------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802
        self.vision_service.stop()
        self.tools.screen_inspector.close()
        self.home_view.cleanup()
        self.wake_listener.stop()
        self.stt.stop_listening()
        self.tts.shutdown()
        if self._worker is not None:
            self._worker.cancel()
            if self._worker.isRunning():
                self._worker.wait(1500)
        for dw in list(self._detached_workers):
            dw.cancel()
            if dw.isRunning():
                dw.wait(1500)
        if self._health_worker and self._health_worker.isRunning():
            self._health_worker.wait(1000)
        self.memory.close()
        super().closeEvent(event)
