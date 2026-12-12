"""G.O.A.T Home HUD with full-height Rocket hologram, exact chamfered right cards, real GPU/CPU/RAM, and stadium pill."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
from datetime import datetime

import httpx
import psutil
from PySide6.QtCore import QObject, QSize, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from tools.system_control import SystemController
from ui.hud_widgets import (
    GlowingCapsuleBar,
    GoatCardFrame,
    GoatInputPillFrame,
    RocketVisionButton,
    make_hud_icon,
)
from ui.orb_widget import AssistantOrbWidget


class _WeatherBridge(QObject):
    loaded = Signal(str, str)


class _PdhGpuMonitor:
    """Lightweight Windows PDH 3D GPU Engine utilization reader (<1ms per sample)."""

    def __init__(self) -> None:
        self._ok = False
        self._query = None
        self._counter = None
        try:
            self._pdh = ctypes.windll.pdh
            q = wintypes.HANDLE()
            c = wintypes.HANDLE()
            if (
                self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(q)) == 0
                and self._pdh.PdhAddEnglishCounterW(
                    q, r"\GPU Engine(*engtype_3D)\Utilization Percentage", 0, ctypes.byref(c)
                )
                == 0
            ):
                self._pdh.PdhCollectQueryData(q)
                self._query = q
                self._counter = c
                self._ok = True
        except Exception:
            self._ok = False

    def read_percent(self) -> int | None:
        if not self._ok or self._query is None or self._counter is None:
            return None
        try:
            if self._pdh.PdhCollectQueryData(self._query) != 0:
                return None

            class _VAL(ctypes.Structure):
                _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

            val = _VAL()
            if self._pdh.PdhGetFormattedCounterValue(self._counter, 0x00000200, None, ctypes.byref(val)) == 0:
                if val.CStatus == 0:
                    return max(0, min(100, int(round(val.doubleValue))))
        except Exception:
            pass
        return None

    def close(self) -> None:
        if self._ok and self._query is not None:
            try:
                self._pdh.PdhCloseQuery(self._query)
            except Exception:
                pass
            self._ok = False


class ChatBubble(QFrame):
    """Crimson & Cyan HUD conversation message bubble."""

    def __init__(self, role: str, text: str, tools: list[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        is_user = role == "user"
        outer = QHBoxLayout(self)
        outer.setContentsMargins(6, 2, 6, 2)

        card = QFrame()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(3)

        if is_user:
            card.setStyleSheet(
                "background-color: rgba(0, 229, 255, 0.13); "
                "border: 1px solid rgba(0, 229, 255, 0.58); "
                "border-radius: 12px;"
            )
            header = QLabel("YOU")
            header.setStyleSheet(
                "color: #00E5FF; font-size: 10px; font-weight: 800; border: none; background: transparent;"
            )
        else:
            card.setStyleSheet(
                "background-color: rgba(11, 16, 30, 0.94); "
                "border: 1px solid rgba(255, 42, 75, 0.65); "
                "border-radius: 12px;"
            )
            header = QLabel("ROCKET")
            header.setStyleSheet(
                "color: #FF2A4B; font-size: 10px; font-weight: 800; border: none; background: transparent;"
            )

        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.setStyleSheet("color: #EFF6FF; font-size: 13px; border: none; background: transparent;")

        card_layout.addWidget(header)
        card_layout.addWidget(body)

        if tools:
            badge = QLabel("Tools: " + ", ".join(tools))
            badge.setWordWrap(True)
            badge.setStyleSheet("color: #7F97B8; font-size: 10px; border: none; background: transparent;")
            card_layout.addWidget(badge)

        card.setMaximumWidth(560)
        if is_user:
            outer.addStretch(1)
            outer.addWidget(card)
        else:
            outer.addWidget(card)
            outer.addStretch(1)


class HomeChatWidget(QWidget):
    """Exact G.O.A.T Home HUD stage with Rocket hologram, 3 right cards, and floating crimson pill."""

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

    def __init__(self, system_ctrl: SystemController | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.system_ctrl = system_ctrl
        self._weather_started = False
        self._weather_bridge = _WeatherBridge(self)
        self._weather_bridge.loaded.connect(self._on_weather_loaded)
        self._gpu_mon = _PdhGpuMonitor()
        self._feed_expanded = False
        self._visual_quality = "balanced"
        self._current_state = "Idle"
        self._build_ui()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._refresh_hud_telemetry)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_hud_telemetry()
        self._clock_timer.start(3000)
        if not self._weather_started:
            self._weather_started = True
            threading.Thread(target=self._fetch_weather_bg, name="RocketWeather", daemon=True).start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._clock_timer.stop()
        super().hideEvent(event)

    def cleanup(self) -> None:
        self._clock_timer.stop()
        self._gpu_mon.close()

    def _fetch_weather_bg(self) -> None:
        try:
            with httpx.Client(timeout=4.0, follow_redirects=True) as client:
                r = client.get("https://wttr.in/?format=j1")
                r.raise_for_status()
                data = r.json()
                cur = data["current_condition"][0]
                temp = cur.get("temp_C", "--")
                desc = cur.get("weatherDesc", [{"value": "Clear"}])[0]["value"]
                self._weather_bridge.loaded.emit(f"{temp}°C", desc[:14])
                return
        except Exception:
            pass
        self._weather_bridge.loaded.emit("--°C", "Clear")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 2, 0, 14)
        root.setSpacing(6)

        # Upper Stage: Center Full-Height Hologram | Right 3 Chamfered Telemetry Cards
        stage = QHBoxLayout()
        stage.setSpacing(10)

        center_col = QVBoxLayout()
        center_col.setSpacing(4)

        self.center_stack = QStackedWidget()
        self.center_stack.setStyleSheet("background: transparent;")

        # Page 0: Pure Rocket Hologram Stage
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
            "color: #FF6B81; font-style: italic; font-weight: 700; font-size: 12px; background: transparent;"
        )
        self.transcript_preview.setVisible(False)
        holo_lay.addWidget(self.transcript_preview)

        self.orb = AssistantOrbWidget()
        holo_lay.addWidget(self.orb, 1)

        # Compact floating response toast (hidden on launch; appears cleanly when Rocket answers)
        self.response_banner = QFrame()
        self.response_banner.setStyleSheet(
            "QFrame { background-color: rgba(8, 13, 26, 0.88); "
            "border: 1px solid rgba(255, 42, 75, 0.60); border-radius: 12px; }"
        )
        rb_lay = QHBoxLayout(self.response_banner)
        rb_lay.setContentsMargins(12, 6, 10, 6)
        rb_lay.setSpacing(8)
        self.current_response_label = QLabel("")
        self.current_response_label.setWordWrap(True)
        self.current_response_label.setMaximumHeight(64)
        self.current_response_label.setStyleSheet("color: #EFF6FF; font-size: 12px; border: none; background: transparent;")
        hide_banner_btn = QPushButton("×")
        hide_banner_btn.setFixedSize(22, 22)
        hide_banner_btn.setStyleSheet(
            "border: none; background: transparent; color: #7F97B8; font-weight: 800; padding: 0;"
        )
        hide_banner_btn.clicked.connect(lambda: self.response_banner.setVisible(False))
        rb_lay.addWidget(self.current_response_label, 1)
        rb_lay.addWidget(hide_banner_btn, 0, Qt.AlignTop)
        self.response_banner.setVisible(False)
        holo_lay.addWidget(self.response_banner)

        self.center_stack.addWidget(holo_page)

        # Page 1: Scrollable Conversation Feed (hidden unless toggled)
        feed_page = QWidget()
        feed_page.setStyleSheet("background: transparent;")
        fp_lay = QVBoxLayout(feed_page)
        fp_lay.setContentsMargins(0, 0, 0, 0)
        fp_lay.setSpacing(6)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(
            "QScrollArea { border: 1px solid rgba(0, 229, 255, 0.35); border-radius: 14px; "
            "background: rgba(7, 11, 22, 0.84); }"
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
        stage.addLayout(center_col, 1)

        # Right HUD Telemetry Column (exact 3 stacked chamfered cards)
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 14, 4, 16)
        right_col.setSpacing(14)

        # 1. Time & Weather Card
        clock_card = GoatCardFrame(bottom_crimson=False)
        clock_card.setFixedWidth(324)
        clock_card.setFixedHeight(96)
        c_lay = QHBoxLayout(clock_card)
        c_lay.setContentsMargins(20, 12, 18, 12)
        c_lay.setSpacing(14)

        time_box = QVBoxLayout()
        time_box.setSpacing(2)
        time_row = QHBoxLayout()
        time_row.setSpacing(4)
        self.time_lbl = QLabel("10:24")
        self.time_lbl.setStyleSheet(
            "color: #5CE8FF; font-size: 27px; font-weight: 800; background: transparent;"
        )
        self.ampm_lbl = QLabel("PM")
        self.ampm_lbl.setStyleSheet(
            "color: #9EEFFF; font-size: 11px; font-weight: 700; padding-top: 9px; background: transparent;"
        )
        time_row.addWidget(self.time_lbl)
        time_row.addWidget(self.ampm_lbl)
        time_row.addStretch(1)

        self.date_lbl = QLabel("Fri, Dec 12, 2026")
        self.date_lbl.setStyleSheet("color: #A4BCD8; font-size: 11px; background: transparent;")
        time_box.addLayout(time_row)
        time_box.addWidget(self.date_lbl)

        divider = QFrame()
        divider.setFixedWidth(1)
        divider.setStyleSheet("background-color: rgba(0, 229, 255, 0.35); border: none;")

        weather_icon_lbl = QLabel()
        weather_icon_lbl.setPixmap(make_hud_icon("weather", "#EFF6FF", 30).pixmap(30, 30))
        weather_icon_lbl.setStyleSheet("background: transparent;")

        weather_box = QVBoxLayout()
        weather_box.setSpacing(1)
        self.temp_lbl = QLabel("--°C")
        self.temp_lbl.setStyleSheet("color: #EFF6FF; font-size: 20px; font-weight: 700; background: transparent;")
        self.weather_desc_lbl = QLabel("Clear")
        self.weather_desc_lbl.setStyleSheet("color: #9BB4D4; font-size: 11px; background: transparent;")
        weather_box.addWidget(self.temp_lbl)
        weather_box.addWidget(self.weather_desc_lbl)

        c_lay.addLayout(time_box, 1)
        c_lay.addWidget(divider)
        c_lay.addWidget(weather_icon_lbl)
        c_lay.addLayout(weather_box)
        right_col.addWidget(clock_card)

        # 2. SYSTEM STATUS Card
        sys_card = GoatCardFrame(bottom_crimson=True)
        sys_card.setFixedWidth(324)
        sys_card.setFixedHeight(162)
        s_lay = QVBoxLayout(sys_card)
        s_lay.setContentsMargins(20, 14, 18, 16)
        s_lay.setSpacing(11)

        sys_hdr = QLabel("SYSTEM STATUS")
        sys_hdr.setStyleSheet(
            "color: #8DEEFF; font-size: 13px; font-weight: 700; letter-spacing: 0.8px; background: transparent;"
        )
        s_lay.addWidget(sys_hdr)

        self.cpu_bar, self.cpu_val_lbl = self._add_stat_row(s_lay, "cpu", "CPU")
        self.ram_bar, self.ram_val_lbl = self._add_stat_row(s_lay, "ram", "RAM")
        self.gpu_bar, self.gpu_val_lbl = self._add_stat_row(s_lay, "gpu", "GPU")
        right_col.addWidget(sys_card)

        # 3. QUICK ACTIONS Card
        qa_card = GoatCardFrame(bottom_crimson=True)
        qa_card.setFixedWidth(324)
        qa_card.setFixedHeight(144)
        qa_lay = QVBoxLayout(qa_card)
        qa_lay.setContentsMargins(14, 14, 14, 16)
        qa_lay.setSpacing(10)

        qa_hdr = QLabel("QUICK ACTIONS")
        qa_hdr.setStyleSheet(
            "color: #8DEEFF; font-size: 13px; font-weight: 700; letter-spacing: 0.8px; background: transparent;"
        )
        qa_lay.addWidget(qa_hdr)

        qa_row = QHBoxLayout()
        qa_row.setSpacing(9)
        tiles = [
            ("play", "#FF3048", "Open App", self.open_apps_requested.emit),
            ("files", "#00E5FF", "Open File", self.open_files_requested.emit),
            ("gamepad", "#7FE8FF", "Game Mode", self.game_mode_requested.emit),
            ("capture", "#7FE8FF", "Capture", self.screen_look_requested.emit),
        ]
        for icon_kind, icon_col, label, handler in tiles:
            tile_col = QVBoxLayout()
            tile_col.setSpacing(4)
            btn = QToolButton()
            btn.setIcon(make_hud_icon(icon_kind, icon_col, 24))
            btn.setIconSize(QSize(24, 24))
            btn.setFixedSize(56, 48)
            btn.setStyleSheet(
                f"QToolButton {{ background-color: rgba(8, 14, 28, 0.90); "
                f"border: 1.5px solid {'rgba(255, 48, 72, 0.80)' if icon_kind == 'play' else 'rgba(0, 229, 255, 0.65)'}; "
                f"border-radius: 9px; }}"
                f"QToolButton:hover {{ border-color: #FFFFFF; background-color: rgba(255, 42, 75, 0.24); }}"
            )
            btn.clicked.connect(handler)

            cap = QLabel(label)
            cap.setAlignment(Qt.AlignCenter)
            cap.setStyleSheet("color: #DDE9FA; font-size: 9.5px; font-weight: 600; background: transparent;")

            tile_col.addWidget(btn, 0, Qt.AlignHCenter)
            tile_col.addWidget(cap)
            qa_row.addLayout(tile_col)
        qa_lay.addLayout(qa_row)
        right_col.addWidget(qa_card)

        right_col.addStretch(1)
        stage.addLayout(right_col)
        root.addLayout(stage, 1)

        # Compact LIVE ROCKET VISION status bar (hidden when OFF; visible whenever sharing/paused/error)
        self.vision_live_bar = QFrame()
        self.vision_live_bar.setObjectName("VisionLiveBar")
        self.vision_live_bar.setFixedHeight(34)
        self.vision_live_bar.setMaximumWidth(680)
        self.vision_live_bar.setStyleSheet(
            "QFrame#VisionLiveBar { background-color: rgba(8, 14, 28, 0.92); "
            "border: 1px solid rgba(255, 36, 60, 0.72); border-radius: 17px; }"
        )
        vl_lay = QHBoxLayout(self.vision_live_bar)
        vl_lay.setContentsMargins(12, 3, 8, 3)
        vl_lay.setSpacing(8)

        self.vision_badge_lbl = QLabel("● LIVE")
        self.vision_badge_lbl.setStyleSheet(
            "color: #FF4D6D; font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; border: none; background: transparent;"
        )
        self.vision_info_lbl = QLabel("Screen Vision Ready")
        self.vision_info_lbl.setStyleSheet(
            "color: #D7E8FC; font-size: 11px; border: none; background: transparent;"
        )

        self._vision_quality = "balanced"
        self.vision_qual_btn = QPushButton("BALANCED")
        self.vision_qual_btn.setFixedHeight(22)
        self.vision_qual_btn.setToolTip("Cycle Rocket Vision quality (Low / Balanced / High)")
        self.vision_qual_btn.setStyleSheet(
            "QPushButton { background: rgba(0, 229, 255, 0.14); color: #7FE8FF; "
            "border: 1px solid rgba(0, 229, 255, 0.45); border-radius: 9px; padding: 1px 8px; font-size: 10px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0, 229, 255, 0.28); color: #FFFFFF; }"
        )
        self.vision_qual_btn.clicked.connect(self._cycle_vision_quality)

        self.vision_pause_btn = QPushButton("Pause")
        self.vision_pause_btn.setFixedHeight(22)
        self.vision_pause_btn.setStyleSheet(
            "QPushButton { background: rgba(255, 255, 255, 0.08); color: #DCE9FA; "
            "border: 1px solid rgba(127, 151, 184, 0.45); border-radius: 9px; padding: 1px 9px; font-size: 10px; font-weight: 700; }"
            "QPushButton:hover { border-color: #00E5FF; color: #FFFFFF; }"
        )
        self.vision_pause_btn.clicked.connect(self.vision_pause_toggled.emit)

        self.vision_stop_btn = QPushButton("Stop Vision")
        self.vision_stop_btn.setFixedHeight(22)
        self.vision_stop_btn.setStyleSheet(
            "QPushButton { background: rgba(255, 36, 60, 0.24); color: #FF8A9A; "
            "border: 1px solid #FF2A4B; border-radius: 9px; padding: 1px 9px; font-size: 10px; font-weight: 700; }"
            "QPushButton:hover { background: #FF243C; color: #FFFFFF; }"
        )
        self.vision_stop_btn.clicked.connect(self.vision_stop_requested.emit)

        vl_lay.addWidget(self.vision_badge_lbl)
        vl_lay.addWidget(self.vision_info_lbl, 1)
        vl_lay.addWidget(self.vision_qual_btn)
        vl_lay.addWidget(self.vision_pause_btn)
        vl_lay.addWidget(self.vision_stop_btn)
        self.vision_live_bar.setVisible(False)

        vbar_row = QHBoxLayout()
        vbar_row.setContentsMargins(0, 0, 222, 0)
        vbar_row.addStretch(1)
        vbar_row.addWidget(self.vision_live_bar, 4)
        vbar_row.addStretch(1)
        root.addLayout(vbar_row)

        # Bottom Centered Floating Crimson Stadium Pill ("Ask Rocket anything...")
        # Exact right balance (222px) centers pill at window x=50% directly below Rocket & AI Podium
        pill_row = QHBoxLayout()
        pill_row.setContentsMargins(0, 0, 222, 2)
        pill_row.addStretch(1)

        pill = GoatInputPillFrame()
        self.input_pill = pill
        pill.setFixedHeight(54)
        pill.setMinimumWidth(520)
        pill.setMaximumWidth(680)
        p_lay = QHBoxLayout(pill)
        p_lay.setContentsMargins(10, 6, 14, 6)
        p_lay.setSpacing(8)

        # 1. Microphone button
        self.mic_btn = QPushButton("")
        self.mic_btn.setIcon(make_hud_icon("mic", "#00E5FF", 21))
        self.mic_btn.setIconSize(QSize(21, 21))
        self.mic_btn.setObjectName("PillMicOff")
        self.mic_btn.setToolTip("Toggle Continuous Voice Listening")
        self.mic_btn.setCheckable(True)
        self.mic_btn.setFixedSize(40, 40)
        self.mic_btn.clicked.connect(self.mic_toggled.emit)
        p_lay.addWidget(self.mic_btn)

        self._is_speaking = False
        self._is_busy = False

        # 2. Text input field
        self.input_box = QLineEdit()
        self.input_box.setObjectName("PillInput")
        self.input_box.setPlaceholderText("Ask Rocket anything...")
        self.input_box.returnPressed.connect(self._on_send_clicked)
        p_lay.addWidget(self.input_box, 1)

        # 3. ROCKET VISION button (directly beside the typing bar)
        self.vision_btn = RocketVisionButton()
        self.vision_btn.clicked.connect(self.vision_toggled.emit)
        p_lay.addWidget(self.vision_btn)

        self.stop_speak_btn = QPushButton("Stop")
        self.stop_speak_btn.setObjectName("DangerButton")
        self.stop_speak_btn.setToolTip("Stop Rocket (Esc or say 'Stop')")
        self.stop_speak_btn.setFixedHeight(32)
        self.stop_speak_btn.setVisible(False)
        self.stop_speak_btn.clicked.connect(self.stop_speaking_requested.emit)
        p_lay.addWidget(self.stop_speak_btn)

        # 4. Send button
        self.send_btn = QPushButton("")
        self.send_btn.setIcon(make_hud_icon("send", "#6BE8FF", 22))
        self.send_btn.setIconSize(QSize(22, 22))
        self.send_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; padding: 4px; }"
            "QPushButton:hover { background: rgba(0, 229, 255, 0.16); border-radius: 16px; }"
        )
        self.send_btn.setToolTip("Send")
        self.send_btn.setFixedSize(36, 36)
        self.send_btn.clicked.connect(self._on_send_clicked)
        p_lay.addWidget(self.send_btn)

        pill_row.addWidget(pill, 4)
        pill_row.addStretch(1)
        root.addLayout(pill_row)

    def _add_stat_row(self, parent_layout: QVBoxLayout, icon_kind: str, name: str) -> tuple[GlowingCapsuleBar, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(8)

        ico = QLabel()
        ico.setPixmap(make_hud_icon(icon_kind, "#6BE8FF", 18).pixmap(18, 18))
        ico.setStyleSheet("background: transparent;")

        lbl = QLabel(name)
        lbl.setFixedWidth(36)
        lbl.setStyleSheet("color: #D7E6FA; font-size: 11px; font-weight: 700; background: transparent;")

        bar = GlowingCapsuleBar()

        val = QLabel("0%")
        val.setFixedWidth(68)
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        val.setStyleSheet("color: #EFF6FF; font-size: 11px; font-weight: 700; background: transparent;")

        row.addWidget(ico)
        row.addWidget(lbl)
        row.addWidget(bar, 1)
        row.addWidget(val)
        parent_layout.addLayout(row)
        return bar, val

    def _on_weather_loaded(self, temp: str, desc: str) -> None:
        self.temp_lbl.setText(temp)
        self.weather_desc_lbl.setText(desc)

    def _refresh_hud_telemetry(self) -> None:
        now = datetime.now()
        self.time_lbl.setText(now.strftime("%I:%M").lstrip("0"))
        self.ampm_lbl.setText(now.strftime("%p"))
        self.date_lbl.setText(now.strftime("%a, %b %d, %Y"))

        try:
            cpu = int(round(psutil.cpu_percent(interval=None)))
            vm = psutil.virtual_memory()
            used_gb = vm.used / (1024**3)
            tot_gb = vm.total / (1024**3)
            gpu_pct = self._gpu_mon.read_percent()
            if gpu_pct is None:
                disk = psutil.disk_usage("C:\\")
                gpu_pct = int(round(disk.percent))

            self.cpu_bar.setValue(cpu)
            self.cpu_val_lbl.setText(f"{cpu}%")
            self.ram_bar.setValue(int(round(vm.percent)))
            self.ram_val_lbl.setText(f"{used_gb:.1f}/{tot_gb:.0f} GB")
            self.gpu_bar.setValue(gpu_pct)
            self.gpu_val_lbl.setText(f"{gpu_pct}%")
        except Exception:
            pass

    def _on_send_clicked(self) -> None:
        text = self.input_box.text().strip()
        if not text:
            return
        self.input_box.clear()
        self.send_requested.emit(text)

    def set_visual_quality(self, quality: str) -> None:
        self._visual_quality = quality if quality in ("low", "balanced", "high") else "balanced"
        self.orb.set_quality(self._visual_quality)
        self.input_pill.set_visual_state(self._current_state, self._visual_quality)

    def set_status(self, state: str, detail: str = "") -> None:
        self._current_state = state
        self.orb.set_state(state)
        self.input_pill.set_visual_state(state, self._visual_quality)
        txt = f"STATUS: {state.upper()}" + (f" — {detail}" if detail else "")
        self.status_label.setText(txt)

    def set_listening_ui(self, listening: bool) -> None:
        self.mic_btn.blockSignals(True)
        self.mic_btn.setChecked(listening)
        self.mic_btn.blockSignals(False)
        if listening:
            self.mic_btn.setIcon(make_hud_icon("mic", "#FFFFFF", 21))
            self.mic_btn.setObjectName("PillMicOn")
        else:
            self.mic_btn.setIcon(make_hud_icon("mic", "#00E5FF", 21))
            self.mic_btn.setObjectName("PillMicOff")
            self.transcript_preview.setText("")
            self.transcript_preview.setVisible(False)
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)

    def _sync_stop_button(self) -> None:
        can_stop = self._is_speaking or self._is_busy
        self.stop_speak_btn.setVisible(can_stop)
        self.stop_speak_btn.setEnabled(can_stop)

    def set_speaking_ui(self, speaking: bool) -> None:
        self._is_speaking = bool(speaking)
        self._sync_stop_button()

    def set_busy(self, busy: bool) -> None:
        self._is_busy = bool(busy)
        # Keep input enabled so the user can always type "stop" or queue another command after cancelling
        self.send_btn.setEnabled(True)
        self.input_box.setEnabled(True)
        self._sync_stop_button()

    def _cycle_vision_quality(self) -> None:
        order = ("low", "balanced", "high")
        idx = order.index(self._vision_quality) if self._vision_quality in order else 1
        nxt = order[(idx + 1) % len(order)]
        self.set_vision_quality_label(nxt)
        self.vision_quality_changed.emit(nxt)

    def set_vision_quality_label(self, quality: str) -> None:
        q = quality if quality in ("low", "balanced", "high") else "balanced"
        self._vision_quality = q
        self.vision_qual_btn.setText(q.upper())

    def set_vision_state(self, state: str, detail: str = "", quality: str = "balanced") -> None:
        norm = (state or "OFF").upper()
        self.vision_btn.set_vision_state(norm, detail)
        self.set_vision_quality_label(quality)

        if norm == "OFF":
            self.vision_live_bar.setVisible(False)
            return

        self.vision_live_bar.setVisible(True)
        if norm == "ACTIVATING":
            self.vision_badge_lbl.setText("◌ SCANNING")
            self.vision_badge_lbl.setStyleSheet(
                "color: #00E5FF; font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; border: none; background: transparent;"
            )
            self.vision_pause_btn.setEnabled(False)
            self.vision_pause_btn.setText("Pause")
        elif norm == "ACTIVE":
            self.vision_badge_lbl.setText("● LIVE")
            self.vision_badge_lbl.setStyleSheet(
                "color: #FF3B5C; font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; border: none; background: transparent;"
            )
            self.vision_pause_btn.setEnabled(True)
            self.vision_pause_btn.setText("Pause")
        elif norm == "PAUSED":
            self.vision_badge_lbl.setText("❚❚ PAUSED")
            self.vision_badge_lbl.setStyleSheet(
                "color: #FFB020; font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; border: none; background: transparent;"
            )
            self.vision_pause_btn.setEnabled(True)
            self.vision_pause_btn.setText("Resume")
        elif norm == "ERROR":
            self.vision_badge_lbl.setText("⚠ ERROR")
            self.vision_badge_lbl.setStyleSheet(
                "color: #FF2A4B; font-size: 10.5px; font-weight: 800; letter-spacing: 0.8px; border: none; background: transparent;"
            )
            self.vision_pause_btn.setEnabled(False)
        if detail:
            self.vision_info_lbl.setText(detail[:62])

    def set_vision_activity(self, summary: str) -> None:
        if summary:
            self.vision_info_lbl.setText(summary[:62])

    def append_message(
        self,
        role: str,
        text: str,
        tools: list[str] | None = None,
        show_banner: bool = True,
    ) -> None:
        bubble = ChatBubble(role, text, tools)
        idx = max(0, self.feed_layout.count() - 1)
        self.feed_layout.insertWidget(idx, bubble)
        if role == "assistant":
            clean_txt = text.strip()
            self.current_response_label.setText(clean_txt)
            self.response_banner.setVisible(show_banner and bool(clean_txt))
        self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum() + 300)

    def load_messages(self, messages: list[dict], show_banner: bool = False) -> None:
        while self.feed_layout.count() > 1:
            item = self.feed_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.response_banner.setVisible(False)
        for msg in messages:
            if msg["role"] in ("user", "assistant"):
                self.append_message(msg["role"], msg["content"], show_banner=show_banner)
