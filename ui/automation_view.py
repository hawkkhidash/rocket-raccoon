"""Automation Tools view: App Launcher, Audio/Media controls, Windows Settings shortcuts, Audit Log."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.memory import MemoryStore
from tools.registry import ToolRegistry


class AutomationToolsView(QWidget):
    """Provides 1-click Windows automation controls and live action audit log."""

    screen_look_requested = Signal()

    def __init__(self, tools: ToolRegistry, memory: MemoryStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tools = tools
        self.memory = memory
        self._build_ui()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh_apps()
        self.refresh_audit_log()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(12)

        top_grid = QGridLayout()
        top_grid.setSpacing(10)

        # 1. App Launcher Card
        app_card = QFrame()
        app_card.setObjectName("Card")
        app_lay = QVBoxLayout(app_card)
        app_lay.setContentsMargins(12, 12, 12, 12)
        app_hdr = QLabel("Quick App Launcher")
        app_hdr.setStyleSheet("color: #FF2A4B; font-weight: 700; background: transparent;")
        app_lay.addWidget(app_hdr)

        search_row = QHBoxLayout()
        self.app_search = QLineEdit()
        self.app_search.setPlaceholderText("Search installed apps (Chrome, Spotify, Notepad...)")
        self.app_search.textChanged.connect(self.refresh_apps)
        launch_btn = QPushButton("Launch")
        launch_btn.setObjectName("PrimaryButton")
        launch_btn.clicked.connect(self.launch_selected_app)
        search_row.addWidget(self.app_search, 1)
        search_row.addWidget(launch_btn)
        app_lay.addLayout(search_row)

        self.app_list = QListWidget()
        self.app_list.setMaximumHeight(150)
        self.app_list.itemDoubleClicked.connect(lambda _: self.launch_selected_app())
        app_lay.addWidget(self.app_list)
        top_grid.addWidget(app_card, 0, 0)

        # 2. Volume, Media & Quick Tools Card
        ctrl_card = QFrame()
        ctrl_card.setObjectName("Card")
        ctrl_lay = QVBoxLayout(ctrl_card)
        ctrl_lay.setContentsMargins(12, 12, 12, 12)
        ctrl_hdr = QLabel("Audio, Media & Screen")
        ctrl_hdr.setStyleSheet("color: #00E5FF; font-weight: 700; background: transparent;")
        ctrl_lay.addWidget(ctrl_hdr)

        vol_row = QHBoxLayout()
        vol_lbl = QLabel("Volume:")
        vol_lbl.setStyleSheet("background: transparent;")
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(50)
        self.vol_slider.sliderReleased.connect(
            lambda: self.tools.system.control_volume("set", self.vol_slider.value())
        )
        mute_btn = QPushButton("Mute")
        mute_btn.clicked.connect(lambda: self.tools.system.control_volume("mute"))
        unmute_btn = QPushButton("Unmute")
        unmute_btn.clicked.connect(lambda: self.tools.system.control_volume("unmute"))
        vol_row.addWidget(vol_lbl)
        vol_row.addWidget(self.vol_slider, 1)
        vol_row.addWidget(mute_btn)
        vol_row.addWidget(unmute_btn)
        ctrl_lay.addLayout(vol_row)

        media_row = QHBoxLayout()
        for label, act in [("Prev", "previous"), ("Play/Pause", "play_pause"), ("Next", "next"), ("Stop", "stop")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, a=act: self.tools.system.control_media(a))
            media_row.addWidget(b)
        ctrl_lay.addLayout(media_row)

        settings_row = QHBoxLayout()
        for label, page in [("Display", "display"), ("Sound", "sound"), ("Wi-Fi", "wifi"), ("Updates", "windows update")]:
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, p=page: self.tools.system.open_windows_settings(p))
            settings_row.addWidget(b)
        ctrl_lay.addLayout(settings_row)

        shot_row = QHBoxLayout()
        shot_btn = QPushButton("Take Screenshot")
        shot_btn.clicked.connect(self._take_screenshot)
        vision_btn = QPushButton("Rocket: Look at My Screen")
        vision_btn.setObjectName("AccentBlueButton")
        vision_btn.clicked.connect(self.screen_look_requested.emit)
        shot_row.addWidget(shot_btn)
        shot_row.addWidget(vision_btn)
        ctrl_lay.addLayout(shot_row)

        top_grid.addWidget(ctrl_card, 0, 1)
        root.addLayout(top_grid)

        # 3. Audit Log
        log_hdr = QHBoxLayout()
        lbl = QLabel("Security & Automation Audit Log")
        lbl.setStyleSheet("font-weight: 700; color: #FF2A4B;")
        ref_btn = QPushButton("Refresh Log")
        ref_btn.clicked.connect(self.refresh_audit_log)
        log_hdr.addWidget(lbl)
        log_hdr.addStretch(1)
        log_hdr.addWidget(ref_btn)
        root.addLayout(log_hdr)

        self.audit_table = QTableWidget(0, 5)
        self.audit_table.setHorizontalHeaderLabels(["Time", "Action", "Target", "Status", "Details"])
        self.audit_table.horizontalHeader().setStretchLastSection(True)
        self.audit_table.setColumnWidth(0, 150)
        self.audit_table.setColumnWidth(1, 130)
        self.audit_table.setColumnWidth(2, 200)
        self.audit_table.setColumnWidth(3, 95)
        root.addWidget(self.audit_table, 1)

    def refresh_apps(self) -> None:
        q = self.app_search.text().strip()
        hits = self.tools.apps.search_apps(q, limit=25)
        self.app_list.clear()
        for h in hits:
            item = QListWidgetItem(f"{h['name']}  —  {h['target']}")
            item.setData(Qt.UserRole, h["name"])
            self.app_list.addItem(item)

    def launch_selected_app(self) -> None:
        cur = self.app_list.currentItem()
        name = cur.data(Qt.UserRole) if cur else self.app_search.text().strip()
        if not name:
            return
        self.tools.apps.open_app(str(name))
        self.refresh_audit_log()

    def _take_screenshot(self) -> None:
        self.tools.screenshot.capture(bypass_confirm=True)
        self.refresh_audit_log()

    def refresh_audit_log(self) -> None:
        rows = self.memory.list_action_logs(limit=60)
        self.audit_table.setRowCount(len(rows))
        for idx, r in enumerate(rows):
            self.audit_table.setItem(idx, 0, QTableWidgetItem(str(r["created_at"])))
            self.audit_table.setItem(idx, 1, QTableWidgetItem(str(r["action"])))
            self.audit_table.setItem(idx, 2, QTableWidgetItem(str(r["target"])))
            self.audit_table.setItem(idx, 3, QTableWidgetItem(str(r["status"])))
            self.audit_table.setItem(idx, 4, QTableWidgetItem(str(r["details"])))
