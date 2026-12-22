"""ROCKET AI — Main Desktop Command Centre Window orchestrating UI, AI brain, voice, vision, and tools."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QPoint, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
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
from ui.holographic_desktop import HolographicDesktopWindow
from ui.hud_widgets import CommandStageBackdrop, TacticalMicroStatusPill, make_tactical_icon
from ui.pc_info_view import PCInfoView
from ui.settings_window import SettingsView
from ui.styles import build_stylesheet, get_palette
from ui.writing_widget import WritingStudioWidget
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
    speech_emotion = Signal(str)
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

    def __init__(self, ai: AIEngine, text: str, is_screen_look: bool = False, attachments: list[str] | None = None) -> None:
        super().__init__()
        self.ai = ai
        self.text = text
        self.is_screen_look = is_screen_look
        self.attachments = list(attachments or [])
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
                attachments=self.attachments or None,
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


class _WeaponsArmoryPanel(QWidget):
    """Visual/theme Cyber Defense Armory status overlay (strictly non-physical safety telemetry)."""

    roast_toggled = Signal()

    def __init__(self, config: ConfigManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._roast_armed = False

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background-color: rgba(255, 48, 79, 0.10); "
            "border: 1px solid rgba(255, 48, 79, 0.55); border-radius: 10px; padding: 10px; }"
        )
        b_lay = QVBoxLayout(banner)
        hdr = QLabel("CYBER ARMORY & SAFETY TELEMETRY (VISUAL INTERFACE)")
        hdr.setStyleSheet("color: #FF6B85; font-size: 13px; font-weight: 800; letter-spacing: 1px; background: transparent;")
        note = QLabel(
            "Physical weapons systems are not present or controllable on desktop hardware. "
            "This tactical module monitors Rocket's live digital protection layers and Roast Mode."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #E8F6FF; font-size: 12px; background: transparent;")
        b_lay.addWidget(hdr)
        b_lay.addWidget(note)
        root.addWidget(banner)

        self.status_list_lbl = QLabel()
        self.status_list_lbl.setWordWrap(True)
        self.status_list_lbl.setStyleSheet(
            "background-color: rgba(4, 15, 32, 0.80); border: 1px solid rgba(0, 217, 255, 0.35); "
            "border-radius: 10px; padding: 14px; color: #BAEFFF; font-size: 12.5px;"
        )
        root.addWidget(self.status_list_lbl)

        self.roast_toggle_btn = QPushButton("ENGAGE ROAST ARMORY MODE")
        self.roast_toggle_btn.setObjectName("DangerButton")
        self.roast_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.roast_toggle_btn.clicked.connect(self.roast_toggled.emit)
        root.addWidget(self.roast_toggle_btn)
        root.addStretch(1)
        self.refresh_status(False)

    def refresh_status(self, roast_active: bool) -> None:
        self._roast_armed = roast_active
        s = self.config.settings
        self.status_list_lbl.setText(
            f"• Search Permission Gate: ARMED (blocks automatic background searches & NetMirror loops)\n"
            f"• Destructive Action Guard: {'ACTIVE' if s.confirm_destructive else 'PERMISSIVE'}\n"
            f"• App Close Confirmation: {'ACTIVE' if s.confirm_app_close else 'PERMISSIVE'}\n"
            f"• Vision Privacy Masking: {'ACTIVE' if getattr(s, 'vision_privacy_redaction', True) else 'OFF'}\n"
            f"• Weapons Control Capability: VISUAL / THEME HUD ONLY (Not Implemented for Hardware)\n"
            f"• Personality Roast Armory: {'🔥 ARMED (SAVAGE)' if roast_active else '🛡 STANDBY (SPICY)'}"
        )
        self.roast_toggle_btn.setText(
            "DISENGAGE ROAST ARMORY MODE" if roast_active else "ENGAGE ROAST ARMORY MODE"
        )


class RocketMainWindow(QMainWindow):
    """Complete ROCKET AI Command Centre Window."""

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
        self._roast_mode = False
        self._interface_style = "original"
        self._overlay_for_holo = False

        self.setWindowTitle("ROCKET AI — Tactical Command Centre")
        self.tools.windows.set_self_hwnd(int(self.winId()))
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            tgt_w = min(1920, max(1280, avail.width()))
            tgt_h = min(1080, max(720, avail.height()))
            self.resize(tgt_w, tgt_h)
        else:
            self.resize(1920, 1080)
        self.setMinimumSize(1024, 600)

        icon_path = self.config.bundle_root / "ui" / "assets" / "rocket_icon.svg"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.confirm_bridge = ConfirmationBridge(self)
        self.tools.guard.set_confirm_callback(self.confirm_bridge.ask_user)

        self.voice_bridge = _VoiceBridge(self)
        self.vision_bridge = _VisionBridge(self)

        self._build_ui()
        self._wire_voice_signals()
        self._wire_vision_signals()
        self.apply_theme(self.config.settings.theme)
        self.apply_visual_quality(getattr(self.config.settings, "visual_quality", "balanced"))
        self.apply_interface_style(
            getattr(self.config.settings, "interface_style", "original"),
            persist=False,
            apply_visibility=False,
        )
        self.home_view.today_panel.configure_privacy(
            bool(getattr(self.config.settings, "location_permission", False)),
            str(getattr(self.config.settings, "location_label", "")),
        )
        self._load_initial_conversation()
        self._refresh_footer_and_header()
        QTimer.singleShot(1200, self._sync_wake_word)
        QTimer.singleShot(300, self._run_startup_health_check)

    # --- UI Construction ---------------------------------------------------------

    def _build_ui(self) -> None:
        self.stage_backdrop = CommandStageBackdrop()
        self.stage_backdrop.setObjectName("MainShell")
        self.setCentralWidget(self.stage_backdrop)

        outer = QVBoxLayout(self.stage_backdrop)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Ultra-minimal transparent corner micro-controls strip (preserves pure full-screen HUD aesthetic)
        self.header_bar = QFrame()
        self.header_bar.setObjectName("TopMicroBar")
        self.header_bar.setFixedHeight(36)
        self.header_bar.setStyleSheet("QFrame#TopMicroBar { background: transparent; border: none; }")
        h_lay = QHBoxLayout(self.header_bar)
        h_lay.setContentsMargins(18, 6, 16, 0)
        h_lay.setSpacing(8)

        self.online_badge = TacticalMicroStatusPill("● OFFLINE (LOCAL)")

        self.settings_btn = QPushButton(" Settings")
        self.settings_btn.setFixedHeight(26)
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setIcon(make_tactical_icon("settings", "#00D9FF", 14))
        self.settings_btn.setStyleSheet(
            "QPushButton { background-color: rgba(4, 15, 32, 0.72); color: #BAEFFF; "
            "border: 1px solid rgba(0, 217, 255, 0.36); border-radius: 13px; padding: 0 10px; "
            "font-size: 10.5px; font-weight: 700; }"
            "QPushButton:hover { border-color: #00D9FF; background-color: rgba(0, 217, 255, 0.18); color: #FFFFFF; }"
        )
        self.settings_btn.clicked.connect(lambda: self.open_command_overlay("settings"))

        self.roast_btn = QPushButton("ROAST")
        self.roast_btn.setFixedHeight(26)
        self.roast_btn.setCursor(Qt.PointingHandCursor)
        self.roast_btn.setProperty("active", "false")
        self.roast_btn.setToolTip("Toggle Roast Mode")
        self._style_roast_micro_btn(False)
        self.roast_btn.clicked.connect(self._trigger_roast_mode)

        self.write_btn = QPushButton("Write")
        self.write_btn.setFixedHeight(26)
        self.write_btn.setCursor(Qt.PointingHandCursor)
        self.write_btn.setToolTip("Open Universal Writing Studio")
        self.write_btn.setStyleSheet(
            "QPushButton { background-color: rgba(4, 15, 32, 0.72); color: #BAEFFF; "
            "border: 1px solid rgba(0, 217, 255, 0.36); border-radius: 13px; padding: 0 10px; "
            "font-size: 10.5px; font-weight: 700; }"
            "QPushButton:hover { border-color: #00D9FF; background-color: rgba(0, 217, 255, 0.18); color: #FFFFFF; }"
        )
        self.write_btn.clicked.connect(lambda: self.open_command_overlay("writing"))

        self.header_vision_pill = QPushButton("● LIVE VISION  ✕")
        self.header_vision_pill.setFixedHeight(26)
        self.header_vision_pill.setVisible(False)
        self.header_vision_pill.clicked.connect(self._stop_rocket_vision)

        self.feed_toggle_btn = QPushButton("Log")
        self.feed_toggle_btn.setFixedHeight(26)
        self.feed_toggle_btn.setCursor(Qt.PointingHandCursor)
        self.feed_toggle_btn.setToolTip("Toggle Conversation Feed on Center Stage")
        self.feed_toggle_btn.setStyleSheet(
            "QPushButton { background-color: rgba(4, 15, 32, 0.72); color: #98EEFF; "
            "border: 1px solid rgba(0, 217, 255, 0.36); border-radius: 13px; padding: 0 10px; "
            "font-size: 10.5px; font-weight: 700; }"
            "QPushButton:hover { border-color: #00D9FF; color: #FFFFFF; }"
        )
        self.feed_toggle_btn.clicked.connect(self._toggle_center_feed)

        # Minimal top-right window controls
        win_box = QFrame()
        win_box.setFixedSize(102, 26)
        win_box.setStyleSheet(
            "QFrame { background-color: rgba(4, 15, 32, 0.78); "
            "border: 1px solid rgba(0, 217, 255, 0.42); border-radius: 13px; }"
        )
        wb_lay = QHBoxLayout(win_box)
        wb_lay.setContentsMargins(6, 0, 6, 0)
        wb_lay.setSpacing(2)
        for ch, handler, col in [
            ("—", self.showMinimized, "#9BE8FF"),
            ("□", self._toggle_maximize, "#9BE8FF"),
            ("✕", self.close, "#FF6B85"),
        ]:
            b = QPushButton(ch)
            b.setFixedSize(26, 22)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ border: none; background: transparent; color: {col}; font-weight: 800; padding: 0; }}"
                "QPushButton:hover { color: #FFFFFF; }"
            )
            b.clicked.connect(handler)
            wb_lay.addWidget(b)

        h_lay.addWidget(self.online_badge)
        h_lay.addWidget(self.settings_btn)
        h_lay.addWidget(self.roast_btn)
        h_lay.addWidget(self.write_btn)
        h_lay.addStretch(1)
        h_lay.addWidget(self.header_vision_pill)
        h_lay.addStretch(1)
        h_lay.addWidget(self.feed_toggle_btn)
        h_lay.addWidget(win_box)
        outer.addWidget(self.header_bar)

        # Primary Stacked Layer: Page 0 = Original Command Centre, Page 1 = Secondary Overlay Drawer
        self.root_stack = QStackedWidget()
        self.root_stack.setStyleSheet("background: transparent;")

        self.home_view = HomeChatWidget(self.tools.system)
        self.holo_desktop_view = HolographicDesktopWindow(self.tools.system)
        self.root_stack.addWidget(self.home_view)

        # Secondary Overlay Container (rendered seamlessly inside translucent dark HUD panel when a command is clicked)
        self.overlay_container = QWidget()
        self.overlay_container.setStyleSheet("background-color: rgba(2, 8, 18, 0.72);")
        oc_lay = QVBoxLayout(self.overlay_container)
        oc_lay.setContentsMargins(36, 16, 36, 24)
        oc_lay.setSpacing(0)

        overlay_surface = QFrame()
        overlay_surface.setObjectName("OverlaySurface")
        os_lay = QVBoxLayout(overlay_surface)
        os_lay.setContentsMargins(16, 12, 16, 14)
        os_lay.setSpacing(10)

        ov_top = QHBoxLayout()
        self.overlay_title_lbl = QLabel("COMMAND MODULE")
        self.overlay_title_lbl.setStyleSheet(
            "color: #00D9FF; font-size: 15px; font-weight: 800; letter-spacing: 1.5px; background: transparent;"
        )
        ov_close_btn = QPushButton("✕ RETURN TO COMMAND CENTRE")
        ov_close_btn.setObjectName("PrimaryButton")
        ov_close_btn.setCursor(Qt.PointingHandCursor)
        ov_close_btn.clicked.connect(self.close_overlay)
        ov_top.addWidget(self.overlay_title_lbl)
        ov_top.addStretch(1)
        ov_top.addWidget(ov_close_btn)
        os_lay.addLayout(ov_top)

        # Secondary functional views (preserving all existing Rocket AI subsystems)
        self.overlay_stack = QStackedWidget()
        self.overlay_stack.setStyleSheet("background: transparent;")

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
        self.weapons_view = _WeaponsArmoryPanel(self.config)
        self.weapons_view.roast_toggled.connect(self._trigger_roast_mode)
        self.writing_view = WritingStudioWidget()
        self.writing_view.regenerate_requested.connect(self._send_user_message)

        # Map overlay index cleanly for every secondary workflow
        self.overlay_stack.addWidget(self.history_view)   # 0 GET INFORMATION / Chat History
        self.overlay_stack.addWidget(self.files_view)     # 1 MANAGE FILES
        self.overlay_stack.addWidget(self.auto_view)      # 2 OPEN APPS / CONTROL SYSTEM / AUTOMATE TASKS
        self.overlay_stack.addWidget(self.pc_view)        # 3 SYSTEM HARDWARE TELEMETRY
        self.overlay_stack.addWidget(self.settings_view)  # 4 SETTINGS
        self.overlay_stack.addWidget(self.weapons_view)   # 5 WEAPONS STATUS (Cyber Defense HUD)
        self.overlay_stack.addWidget(self.writing_view)   # 6 UNIVERSAL WRITING STUDIO

        # Sub-navigation strip inside GET INFORMATION so user can switch History <-> Live PC Info easily
        self.info_switcher = QFrame()
        self.info_switcher.setStyleSheet("background: transparent;")
        is_lay = QHBoxLayout(self.info_switcher)
        is_lay.setContentsMargins(0, 0, 0, 0)
        is_lay.setSpacing(8)
        b_hist = QPushButton("Conversation History")
        b_hist.clicked.connect(lambda: self.overlay_stack.setCurrentWidget(self.history_view))
        b_pc = QPushButton("Full PC Telemetry")
        b_pc.clicked.connect(lambda: self.overlay_stack.setCurrentWidget(self.pc_view))
        b_set = QPushButton("AI & System Settings")
        b_set.clicked.connect(lambda: self.open_command_overlay("settings"))
        is_lay.addWidget(b_hist)
        is_lay.addWidget(b_pc)
        is_lay.addWidget(b_set)
        is_lay.addStretch(1)
        os_lay.addWidget(self.info_switcher)
        os_lay.addWidget(self.overlay_stack, 1)

        oc_lay.addWidget(overlay_surface, 1)
        self.root_stack.addWidget(self.overlay_container)
        outer.addWidget(self.root_stack, 1)

        # Internal telemetry state holders (accessible to backend/tests)
        self.footer_mic = QLabel("")
        self.footer_ai = QLabel("")
        self.footer_model = QLabel("")

        # Wire Command Centre & Holographic Desktop signals to the shared Rocket AI backend
        for view in (self.home_view, self.holo_desktop_view):
            view.send_requested.connect(self._send_user_message)
            view.mic_toggled.connect(self._toggle_mic_listening)
            view.stop_speaking_requested.connect(self._interrupt_rocket)
            view.vision_toggled.connect(self._toggle_rocket_vision)
            view.vision_pause_toggled.connect(self._toggle_vision_pause)
            view.vision_stop_requested.connect(self._stop_rocket_vision)
            view.vision_quality_changed.connect(self._on_vision_quality_changed)
            view.command_shortcut_requested.connect(self._on_command_shortcut)

        self.home_view.screen_look_requested.connect(self._trigger_screen_look)
        self.holo_desktop_view.switch_interface_requested.connect(
            lambda st: self.apply_interface_style(st, persist=True)
        )
        self.holo_desktop_view.roast_requested.connect(self._trigger_roast_mode)
        self.holo_desktop_view.minimize_requested.connect(self.holo_desktop_view.showMinimized)
        self.holo_desktop_view.close_requested.connect(self.close)

        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._esc_shortcut.activated.connect(self._on_escape_pressed)

        self.auto_view.screen_look_requested.connect(self._trigger_screen_look)
        self.history_view.conversation_selected.connect(self._load_conversation_id)
        self.history_view.new_conversation_requested.connect(self._start_new_chat)

        self.settings_view.settings_applied.connect(self._on_settings_applied)
        self.settings_view.theme_changed.connect(self.apply_theme)
        self.settings_view.interface_style_changed.connect(
            lambda st: self.apply_interface_style(st, persist=False)
        )
        self.settings_view.visual_quality_changed.connect(self.apply_visual_quality)
        self.settings_view.history_cleared.connect(self._load_initial_conversation)

    def _style_roast_micro_btn(self, active: bool) -> None:
        if active:
            self.roast_btn.setStyleSheet(
                "QPushButton { background-color: rgba(255, 48, 79, 0.30); color: #FFFFFF; "
                "border: 1.4px solid #FF304F; border-radius: 13px; padding: 0 11px; "
                "font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; }"
            )
        else:
            self.roast_btn.setStyleSheet(
                "QPushButton { background-color: rgba(4, 15, 32, 0.72); color: #00D9FF; "
                "border: 1px solid rgba(0, 217, 255, 0.38); border-radius: 13px; padding: 0 11px; "
                "font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; }"
                "QPushButton:hover { border-color: #FF304F; color: #FFD6DE; }"
            )

    # --- Frameless Window Drag & Maximize ----------------------------------------

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and (
            self.header_bar.geometry().contains(event.position().toPoint())
            or (not self.header_bar.isVisible() and event.position().y() <= 44)
        ):
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.tools.windows.set_self_hwnd(int(self.winId()))
        if self._interface_style == "holographic_desktop" and not self._overlay_for_holo:
            QTimer.singleShot(0, self._present_active_interface)

    def _present_active_interface(self) -> None:
        if self._interface_style == "holographic_desktop" and not self._overlay_for_holo:
            self.hide()
            self.holo_desktop_view.show()
            self.holo_desktop_view.raise_()
            self.tools.windows.set_self_hwnd(int(self.holo_desktop_view.winId()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton and not self.isMaximized():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None

    # --- Command Centre Actions & Overlay Navigation -----------------------------

    def _toggle_center_feed(self) -> None:
        self.close_overlay()
        self.home_view.toggle_feed_page()
        self.holo_desktop_view.toggle_feed_page()

    def _on_escape_pressed(self) -> None:
        if self.root_stack.currentIndex() == 1:
            self.close_overlay()
        else:
            self._interrupt_rocket()

    @Slot(str)
    def _on_command_shortcut(self, key: str) -> None:
        if key == "tactical_scan":
            self._run_tactical_scan()
        else:
            self.open_command_overlay(key)

    def _broadcast_status(self, state: str, detail: str = "") -> None:
        self.home_view.set_status(state, detail)
        self.holo_desktop_view.set_status(state, detail)

    def _broadcast_busy(self, busy: bool) -> None:
        self.home_view.set_busy(busy)
        self.holo_desktop_view.set_busy(busy)

    def _broadcast_speaking(self, speaking: bool) -> None:
        self.home_view.set_speaking_ui(speaking)
        self.holo_desktop_view.set_speaking_ui(speaking)

    def _broadcast_listening(self, listening: bool) -> None:
        self.home_view.set_listening_ui(listening)
        self.holo_desktop_view.set_listening_ui(listening)

    def _broadcast_append(self, role: str, content: str, tools: list[str] | None = None) -> None:
        self.home_view.append_message(role, content, tools=tools)
        self.holo_desktop_view.append_message(role, content, tools=tools)

    def _run_tactical_scan(self) -> None:
        """Execute a live diagnostic system & security posture scan (or analyze Vision screen)."""
        self.close_overlay()
        self._broadcast_status("Executing", "Running Tactical Diagnostic Scan...")
        tel = self.tools.system.get_live_hud_telemetry()
        net_lbl = f"Online ({tel['network_kbps']:.1f} KB/s)" if tel["network_online"] else "Offline"
        vis_lbl = f"LIVE ({self.vision_service.state})" if self.vision_service.is_running else "OFF (Click Eye icon to share)"
        summary = (
            f"TACTICAL SCAN COMPLETE — Host `{tel['hostname']}` | "
            f"CPU: {tel['cpu_percent']}% | RAM: {tel['ram_percent']}% ({tel['ram_used_gb']}/{tel['ram_total_gb']} GB) | "
            f"Storage: {tel['storage_free_gb']} GB free | Network: {net_lbl} | Screen Vision: {vis_lbl}."
        )
        self._broadcast_append("assistant", summary, tools=["tactical_scan"])
        self._broadcast_status("Success", "Tactical Scan nominal")
        if self.vision_service.is_active:
            self._send_user_message("Inspect my active screen right now and report any errors or important elements.")
        else:
            QTimer.singleShot(1400, lambda: self._broadcast_status("Idle"))

    def open_command_overlay(self, key: str) -> None:
        titles = {
            "open_apps": "OPEN APPS — QUICK LAUNCHER",
            "control_system": "CONTROL SYSTEM — AUDIO, MEDIA & WINDOWS",
            "weapons_status": "WEAPONS STATUS — CYBER DEFENSE ARMORY (VISUAL)",
            "get_information": "GET INFORMATION — CONVERSATIONS & TELEMETRY",
            "manage_files": "MANAGE FILES — PERMISSION-CONTROLLED EXPLORER",
            "automate_tasks": "AUTOMATE TASKS — AUDIT LOG & MACROS",
            "settings": "ROCKET AI — SYSTEM & AI SETTINGS",
            "writing": "ROCKET AI — UNIVERSAL WRITING STUDIO",
        }
        self.overlay_title_lbl.setText(titles.get(key, "COMMAND MODULE"))
        self.info_switcher.setVisible(key == "get_information")

        if key in ("open_apps", "control_system", "automate_tasks"):
            self.overlay_stack.setCurrentWidget(self.auto_view)
        elif key == "manage_files":
            self.overlay_stack.setCurrentWidget(self.files_view)
        elif key == "get_information":
            self.overlay_stack.setCurrentWidget(self.history_view)
        elif key == "weapons_status":
            self.weapons_view.refresh_status(self._roast_mode)
            self.overlay_stack.setCurrentWidget(self.weapons_view)
        elif key == "settings":
            self.overlay_stack.setCurrentWidget(self.settings_view)
        elif key == "writing":
            self.overlay_stack.setCurrentWidget(self.writing_view)
        if self._interface_style == "holographic_desktop":
            self._overlay_for_holo = True
            self.root_stack.setCurrentIndex(1)
            self.show()
            self.raise_()
            self.activateWindow()
        else:
            self.root_stack.setCurrentIndex(1)

    def close_overlay(self) -> None:
        self.root_stack.setCurrentIndex(0)
        self._overlay_for_holo = False
        if self._interface_style == "holographic_desktop":
            self.hide()
            self.holo_desktop_view.show()
            self.holo_desktop_view.raise_()
            self.tools.windows.set_self_hwnd(int(self.holo_desktop_view.winId()))

    def apply_interface_style(
        self,
        style: str,
        persist: bool = False,
        apply_visibility: bool = True,
    ) -> None:
        """Switch seamlessly between Original Interface (Default) and Transparent Rocket Holographic Desktop."""
        st = "holographic_desktop" if style == "holographic_desktop" else "original"
        self._interface_style = st
        self._overlay_for_holo = False

        if hasattr(self, "settings_view") and hasattr(self.settings_view, "interface_style_combo"):
            idx = self.settings_view.interface_style_combo.findData(st)
            if idx >= 0 and self.settings_view.interface_style_combo.currentIndex() != idx:
                self.settings_view.interface_style_combo.blockSignals(True)
                self.settings_view.interface_style_combo.setCurrentIndex(idx)
                self.settings_view.interface_style_combo.blockSignals(False)
        if persist and getattr(self.config.settings, "interface_style", "original") != st:
            self.config.settings.interface_style = st
            self.config.save_settings()

        if not apply_visibility:
            return
        self.root_stack.setCurrentIndex(0)
        if st == "holographic_desktop":
            self.hide()
            self.holo_desktop_view.show()
            self.holo_desktop_view.raise_()
            self.holo_desktop_view.activateWindow()
            self.tools.windows.set_self_hwnd(int(self.holo_desktop_view.winId()))
        else:
            self.holo_desktop_view.hide()
            self.show()
            self.raise_()
            self.activateWindow()
            self.tools.windows.set_self_hwnd(int(self.winId()))

    def apply_theme(self, theme_name: str) -> None:
        self.setStyleSheet(build_stylesheet(theme_name))
        pal = get_palette(theme_name)
        self.home_view.orb.set_theme_colors(pal["accent_primary"], pal["accent_secondary"])

    def apply_visual_quality(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        self.stage_backdrop.set_quality(q)
        self.home_view.set_visual_quality(q)
        self.holo_desktop_view.set_visual_quality(q)

    def _on_settings_applied(self) -> None:
        self.home_view.today_panel.configure_privacy(
            bool(getattr(self.config.settings, "location_permission", False)),
            str(getattr(self.config.settings, "location_label", "")),
        )
        self._refresh_footer_and_header()
        self.files_view.refresh_directory()
        self._sync_wake_word()
        self._run_startup_health_check()

    def _run_startup_health_check(self) -> None:
        if not self.config.has_api_credentials():
            self._refresh_footer_and_header()
            return
        if self._health_worker and self._health_worker.isRunning():
            return
        self._health_worker = _StartupHealthWorker(self.ai_engine)
        self._health_worker.completed.connect(lambda _ok, _msg: self._refresh_footer_and_header())
        self._health_worker.start()

    def _refresh_footer_and_header(self) -> None:
        online = self.config.has_api_credentials() and self.ai_engine.last_connection_ok
        if online:
            self.online_badge.set_online_state("● ONLINE", True)
            self.footer_ai.setText(f"AI: Connected ({self.config.settings.api_provider})")
            self.holo_desktop_view.set_online_status("● ONLINE", True, self.footer_ai.text())
        elif self.config.has_api_credentials():
            self.online_badge.set_online_state("● API ERROR", False)
            self.footer_ai.setText(f"AI: {self.ai_engine.last_status_message}")
            self.holo_desktop_view.set_online_status("● API ERROR", False, self.footer_ai.text())
        else:
            self.online_badge.set_online_state("● OFFLINE (LOCAL)", False)
            self.footer_ai.setText("AI: Offline (Set API Key in Settings)")
            self.holo_desktop_view.set_online_status("● OFFLINE", False, self.footer_ai.text())

        self.online_badge.setToolTip(f"{self.footer_ai.text()} | Model: {self.config.settings.model}")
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
        self.holo_desktop_view.load_messages(msgs, show_banner=False)

    def _load_conversation_id(self, cid: int) -> None:
        self.conversation.switch_conversation(cid)
        msgs = self.conversation.get_display_messages()
        self.home_view.load_messages(msgs)
        self.holo_desktop_view.load_messages(msgs)
        self.close_overlay()

    def _start_new_chat(self) -> None:
        self.conversation.start_new_conversation("New Session")
        self.home_view.load_messages([])
        self.holo_desktop_view.load_messages([])
        greeting = self.personality.get_startup_greeting(self.config.has_api_credentials())
        self._broadcast_append("assistant", greeting)
        self.close_overlay()

    def _sync_voice_gate(self, suppress_cooldown: bool = False) -> None:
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
        was_active = False
        if self._worker is not None and not self._worker.cancelled:
            self._worker.cancel()
            if self._worker.isRunning():
                self._detached_workers.append(self._worker)
            self._worker = None
            was_active = True
        self.tools.web.cancel_pending()
        if self.tts.is_speaking or self.tts.current_spoken_text:
            was_active = True
        scroll_res = self.tools.browser.stop_scrolling()
        if scroll_res.get("was_running"):
            was_active = True
        self.tts.stop()
        self._broadcast_busy(False)
        self._broadcast_speaking(False)
        self._sync_voice_gate(suppress_cooldown=suppress_cooldown)
        if self.stt.is_listening:
            self._broadcast_status("Listening", "Stopped — listening...")
        elif was_active:
            self._broadcast_status("Idle", "Stopped")
        else:
            self._broadcast_status("Idle")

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
                self._broadcast_listening(False)
            return

        if worker_busy and self._worker is not None:
            self._worker.cancel()
            self._detached_workers.append(self._worker)
            self._worker = None

        attachments = self.home_view.take_attachments()
        self.close_overlay()
        self.tools.web.reset_cancel()
        self.tts.stop()
        display_msg = cleaned if not attachments else f"{cleaned}\n[Attached: {', '.join(Path(a).name for a in attachments)}]"
        self._broadcast_append("user", display_msg)
        self._broadcast_busy(True)
        self._broadcast_status("Thinking", "Processing request...")

        worker = _AIWorker(self.ai_engine, cleaned, is_screen_look=False, attachments=attachments)
        self._worker = worker
        self._sync_voice_gate()
        worker.status_update.connect(lambda s, w=worker: self._on_worker_status(w, s))
        worker.finished_response.connect(lambda resp, w=worker: self._on_ai_response(w, resp))
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def _on_worker_status(self, worker: _AIWorker, status: str) -> None:
        if worker is self._worker and not worker.cancelled:
            self._broadcast_status("Executing", status)

    def _trigger_roast_mode(self) -> None:
        self._roast_mode = not self._roast_mode
        self.personality.set_roast_mode(self._roast_mode)
        self.roast_btn.setProperty("active", "true" if self._roast_mode else "false")
        self._style_roast_micro_btn(self._roast_mode)
        self.home_view.commands_panel.set_weapons_armed(self._roast_mode)
        self.holo_desktop_view.set_roast_active(self._roast_mode)
        self.weapons_view.refresh_status(self._roast_mode)

        if self._roast_mode:
            self.close_overlay()
            if not self.stt.is_listening and self.stt.is_model_available():
                self._toggle_mic_listening()
            self._send_user_message(
                "Roast mode just got turned on! Check my CPU, RAM, and running apps right now, "
                "roast the hell out of me and my PC setup, and dare me to ask my next question."
            )
        else:
            self._interrupt_rocket("roast_off")
            self._broadcast_append(
                "assistant",
                "Roast mode disengaged. You survived—barely. Back to regular spicy genius mode.",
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
        self.close_overlay()
        self._broadcast_append("user", "Look at my screen and tell me what you see.")
        self._broadcast_busy(True)
        self._broadcast_status("Executing", "Capturing & analyzing screen...")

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
        self._broadcast_busy(False)
        self._broadcast_append("assistant", resp.text, tools=resp.used_tools)
        self._refresh_footer_and_header()

        w_content = getattr(resp, "writing_content", "")
        if w_content:
            self.writing_view.set_document(
                getattr(resp, "writing_title", "Writing Studio"),
                getattr(resp, "writing_prompt", ""),
                w_content,
            )
            self.open_command_overlay("writing")

        if self.config.settings.tts_enabled and self.tts.is_available and resp.text.strip():
            self._broadcast_status("Speaking", "Voice output active")
            spoken_line = (
                "Draft's ready in Writing Studio, boss. Edit, copy, or export whenever you're set."
                if (w_content and len(w_content) > 260)
                else resp.text
            )
            self.tts.speak(spoken_line)
            self._sync_voice_gate()
        elif resp.error:
            self._sync_voice_gate()
            self._broadcast_status("Error", resp.error[:80])
        else:
            self._sync_voice_gate()
            if resp.used_tools:
                self._broadcast_status("Success", f"Completed ({', '.join(resp.used_tools[:2])})")
            elif self.stt.is_listening:
                self._broadcast_status("Listening", "Continuous voice active...")
            else:
                self._broadcast_status("Idle")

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
        self.holo_desktop_view.set_vision_state(state, detail, quality=q)
        if state == VISION_ACTIVE:
            self.header_vision_pill.setText("● LIVE VISION  ✕")
            self.header_vision_pill.setStyleSheet(
                "QPushButton { background-color: rgba(0, 217, 255, 0.18); color: #00F5FF; "
                "border: 1.5px solid #00D9FF; border-radius: 13px; padding: 0 12px; "
                "font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; }"
                "QPushButton:hover { background-color: #FF304F; border-color: #FF304F; color: #FFFFFF; }"
            )
            self.header_vision_pill.setVisible(True)
        elif state == VISION_PAUSED:
            self.header_vision_pill.setText("❚❚ VISION PAUSED  ✕")
            self.header_vision_pill.setStyleSheet(
                "QPushButton { background-color: rgba(255, 184, 48, 0.16); color: #FFD07A; "
                "border: 1.5px solid #FFB830; border-radius: 13px; padding: 0 12px; "
                "font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; }"
                "QPushButton:hover { background-color: #FF304F; color: #FFFFFF; }"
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
        self.holo_desktop_view.set_vision_activity(label)

    @Slot(str)
    def _on_vision_screen_event(self, summary: str) -> None:
        if summary:
            self.home_view.set_vision_activity(summary)
            self.holo_desktop_view.set_vision_activity(summary)

    # --- Voice & Wake-Word Integration -------------------------------------------

    def _wire_voice_signals(self) -> None:
        self.tts.set_speaking_callback(lambda sp: self.voice_bridge.speaking_changed.emit(sp))
        self.tts.set_viseme_callback(
            lambda oy, sx, th, pr, en: self.voice_bridge.speech_viseme.emit(oy, sx, th, pr, en)
        )
        self.tts.set_emotion_callback(lambda emo: self.voice_bridge.speech_emotion.emit(emo))

        self.voice_bridge.speaking_changed.connect(self._on_speaking_changed)
        self.voice_bridge.speech_viseme.connect(self._on_speech_viseme)
        self.voice_bridge.speech_emotion.connect(self._on_speech_emotion)
        self.voice_bridge.partial_text.connect(self._on_partial_voice_text)
        self.voice_bridge.final_text.connect(self._on_voice_final)
        self.voice_bridge.interrupt_requested.connect(self._on_voice_interrupt)
        self.voice_bridge.barge_in_speech.connect(self._on_barge_in_speech)
        self.voice_bridge.stt_unclear.connect(self._on_stt_unclear)
        self.voice_bridge.audio_level.connect(self._on_audio_level)
        self.voice_bridge.stt_error.connect(self._on_stt_error)
        self.voice_bridge.stt_stopped.connect(self._on_stt_stopped)
        self.voice_bridge.wake_detected.connect(self._on_wake_word_triggered)
        self.voice_bridge.wake_status.connect(lambda s: self.footer_mic.setText(s))

    @Slot(float, float, float, float, float)
    def _on_speech_viseme(self, oy: float, sx: float, th: float, pr: float, en: float) -> None:
        self.home_view.orb.set_speech_viseme(oy, sx, th, pr, en)
        self.holo_desktop_view.orb.set_speech_viseme(oy, sx, th, pr, en)

    @Slot(str)
    def _on_speech_emotion(self, emotion: str) -> None:
        self.home_view.orb.set_emotion(emotion)
        self.holo_desktop_view.orb.set_emotion(emotion)

    @Slot(float)
    def _on_audio_level(self, lv: float) -> None:
        self.home_view.set_audio_level(lv)
        self.holo_desktop_view.set_audio_level(lv)

    @Slot(str)
    def _on_partial_voice_text(self, text: str) -> None:
        cleaned = (text or "").strip()
        for view in (self.home_view, self.holo_desktop_view):
            view.transcript_preview.setText(f'Hearing: "{cleaned}"' if cleaned else "")
            view.transcript_preview.setVisible(bool(cleaned))
        if cleaned:
            self.home_view.listening_panel.set_mode("LISTENING", cleaned)

    @Slot(str)
    def _on_voice_interrupt(self, command: str) -> None:
        self._interrupt_rocket(f"voice:{command}")

    @Slot(str)
    def _on_barge_in_speech(self, partial_text: str) -> None:
        self._interrupt_rocket(f"barge_speech:{partial_text}", suppress_cooldown=True)
        cleaned = (partial_text or "").strip()
        if cleaned:
            for view in (self.home_view, self.holo_desktop_view):
                view.transcript_preview.setText(f'Hearing: "{cleaned}"')
                view.transcript_preview.setVisible(True)

    @Slot(str)
    def _on_stt_unclear(self, raw_guess: str) -> None:
        msg = "Didn't quite catch that clearly—mind repeating it, boss?"
        self._broadcast_status("Listening", "Say that again cleanly...")
        self._broadcast_append("assistant", msg)
        if self.config.settings.tts_enabled and self.tts.is_available:
            self.tts.speak(msg)

    @Slot(bool)
    def _on_speaking_changed(self, speaking: bool) -> None:
        self._broadcast_speaking(speaking)
        worker_busy = bool(self._worker and self._worker.isRunning() and not self._worker.cancelled)
        self._sync_voice_gate()
        if speaking:
            self._broadcast_status("Speaking")
        elif not worker_busy:
            if self.stt.is_listening:
                self._broadcast_status("Listening", "Continuous voice active...")
            else:
                self._broadcast_status("Idle")

    def _toggle_mic_listening(self) -> None:
        if self.stt.is_listening:
            self.stt.stop_listening()
            self._broadcast_listening(False)
            self._sync_voice_gate()
            return

        if not self.stt.is_model_available():
            self._broadcast_listening(False)
            ans = QMessageBox.question(
                self,
                "Offline Speech Model Required",
                "Voice input uses the lightweight offline Vosk English model (~40MB). "
                "Open Settings > Voice & Speech to download it now?",
            )
            if ans == QMessageBox.Yes:
                self.open_command_overlay("settings")
                self.settings_view.tabs.setCurrentIndex(1)
            return

        self.tts.stop()
        self.wake_listener.set_paused(True)
        self._broadcast_listening(True)
        self._broadcast_status("Listening", "Continuous voice active...")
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
            self._broadcast_status("Listening", "Stopped.")
            return
        self._send_user_message(cleaned)

    @Slot(str)
    def _on_stt_error(self, err: str) -> None:
        QMessageBox.warning(self, "Microphone / Speech Error", err)

    @Slot()
    def _on_stt_stopped(self) -> None:
        self._broadcast_listening(False)
        self.wake_listener.set_paused(False)
        if not self.tts.is_speaking and not (self._worker and self._worker.isRunning()):
            self._broadcast_status("Idle")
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
        self.holo_desktop_view.cleanup()
        self.holo_desktop_view.close()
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
