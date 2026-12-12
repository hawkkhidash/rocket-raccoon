"""Live PC Information and system telemetry dashboard."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tools.system_control import SystemController


class PCInfoView(QWidget):
    """Displays real-time CPU, RAM, Battery, Disk drives, and top processes."""

    def __init__(self, system_ctrl: SystemController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.system_ctrl = system_ctrl
        self._build_ui()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_stats)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh_stats()
        self._timer.start(2500)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("SYSTEM TELEMETRY")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #00E5FF;")
        refresh_btn = QPushButton("Refresh Now")
        refresh_btn.clicked.connect(self.refresh_stats)
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(refresh_btn)
        root.addLayout(top)

        # Cards row
        grid = QGridLayout()
        grid.setSpacing(10)

        self.sys_card = self._make_card("System Hardware")
        self.sys_label = QLabel("Loading...")
        self.sys_label.setWordWrap(True)
        self.sys_label.setStyleSheet("background: transparent;")
        self.sys_card.layout().addWidget(self.sys_label)
        grid.addWidget(self.sys_card, 0, 0)

        self.perf_card = self._make_card("CPU & Memory Load")
        self.cpu_bar = QProgressBar()
        self.cpu_bar.setFormat("CPU: %p%")
        self.ram_bar = QProgressBar()
        self.ram_bar.setFormat("RAM: %p%")
        self.ram_detail = QLabel("")
        self.ram_detail.setStyleSheet("color: #8F9BB3; background: transparent;")
        self.perf_card.layout().addWidget(self.cpu_bar)
        self.perf_card.layout().addWidget(self.ram_bar)
        self.perf_card.layout().addWidget(self.ram_detail)
        grid.addWidget(self.perf_card, 0, 1)

        self.batt_card = self._make_card("Power & Battery")
        self.batt_label = QLabel("Checking...")
        self.batt_label.setWordWrap(True)
        self.batt_label.setStyleSheet("background: transparent;")
        self.batt_card.layout().addWidget(self.batt_label)
        grid.addWidget(self.batt_card, 1, 0)

        self.disk_card = self._make_card("Storage Drives")
        self.disk_layout = QVBoxLayout()
        self.disk_card.layout().addLayout(self.disk_layout)
        grid.addWidget(self.disk_card, 1, 1)

        root.addLayout(grid)

        proc_lbl = QLabel("Top Memory Processes")
        proc_lbl.setStyleSheet("font-weight: 700; color: #FF2A4B;")
        root.addWidget(proc_lbl)

        self.proc_table = QTableWidget(0, 3)
        self.proc_table.setHorizontalHeaderLabels(["PID", "Process", "RAM (MB)"])
        self.proc_table.horizontalHeader().setStretchLastSection(True)
        self.proc_table.setColumnWidth(0, 90)
        self.proc_table.setColumnWidth(1, 320)
        root.addWidget(self.proc_table, 1)

    def _make_card(self, title: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        hdr = QLabel(title)
        hdr.setStyleSheet("color: #FF2A4B; font-weight: 700; background: transparent;")
        lay.addWidget(hdr)
        return card

    def refresh_stats(self) -> None:
        info = self.system_ctrl.get_system_info()
        self.sys_label.setText(
            f"Host: {info['hostname']}\n"
            f"OS: {info['os']}\n"
            f"CPU: {info['processor']}\n"
            f"Cores: {info['cpu_cores_physical']} physical / {info['cpu_cores_logical']} logical\n"
            f"Uptime: {info['uptime']}"
        )

        usage = self.system_ctrl.get_resource_usage()
        self.cpu_bar.setValue(int(round(usage["cpu_percent"])))
        self.ram_bar.setValue(int(round(usage["ram_percent"])))
        self.ram_detail.setText(
            f"{usage['ram_used_gb']} GB used / {usage['ram_total_gb']} GB total"
        )

        batt = self.system_ctrl.get_battery_status()
        if not batt.get("has_battery"):
            self.batt_label.setText(batt.get("message", "No battery detected."))
        else:
            plug = "Plugged In" if batt["power_plugged"] else "On Battery"
            self.batt_label.setText(
                f"Charge: {batt['percent']}%\n"
                f"Status: {plug}\n"
                f"Time: {batt['time_remaining']}"
            )

        # Clear and rebuild drive bars
        while self.disk_layout.count():
            item = self.disk_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        disks = self.system_ctrl.get_disk_space().get("drives", [])
        for d in disks:
            lbl = QLabel(f"{d['drive']} ({d['free_gb']} GB free of {d['total_gb']} GB)")
            lbl.setStyleSheet("background: transparent; font-size: 12px;")
            bar = QProgressBar()
            bar.setValue(int(round(d["used_percent"])))
            bar.setFormat(f"{d['used_percent']}% used")
            self.disk_layout.addWidget(lbl)
            self.disk_layout.addWidget(bar)

        procs = usage.get("top_memory_processes", [])
        self.proc_table.setRowCount(len(procs))
        for idx, p in enumerate(procs):
            self.proc_table.setItem(idx, 0, QTableWidgetItem(str(p["pid"])))
            self.proc_table.setItem(idx, 1, QTableWidgetItem(str(p["name"])))
            self.proc_table.setItem(idx, 2, QTableWidgetItem(str(p["ram_mb"])))
