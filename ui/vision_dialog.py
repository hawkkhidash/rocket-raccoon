"""
Screen-sharing permission, capture-source picker, and quality selector dialog
for ROCKET VISION.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)


_QUALITY_DESCRIPTIONS = {
    "low": "LOW — Lightweight (~2 FPS, 960px, low CPU/RAM)",
    "balanced": "BALANCED — Live awareness (~4 FPS, 1280px, recommended)",
    "high": "HIGH — Detailed vision (~6 FPS, 1600px, richer OCR)",
}


class VisionPermissionDialog(QDialog):
    """Explicit opt-in permission dialog for ROCKET VISION screen capture."""

    def __init__(
        self,
        capture,
        window_controller=None,
        current_quality: str = "balanced",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._capture = capture
        self._win_ctrl = window_controller
        self._sources = []

        self.selected_source_id: str = "monitor:1"
        self.selected_source_label: str = "Primary Screen"
        self.selected_quality: str = (
            current_quality if current_quality in _QUALITY_DESCRIPTIONS else "balanced"
        )

        self.setWindowTitle("ROCKET VISION — Screen Sharing Permission")
        self.setModal(True)
        self.setMinimumSize(620, 440)
        self._build_ui()
        self._populate_sources()

    def _build_ui(self) -> None:
        self.setStyleSheet(
            """
            QDialog {
                background-color: #080d18;
                color: #e6f2ff;
                border: 1px solid #1f7bff;
            }
            QLabel {
                color: #d7e8ff;
                font-family: "Segoe UI", sans-serif;
            }
            QListWidget {
                background-color: #0c1424;
                border: 1px solid #1f487e;
                border-radius: 6px;
                color: #e6f2ff;
                padding: 4px;
            }
            QListWidget::item {
                padding: 6px 8px;
                border-radius: 4px;
            }
            QListWidget::item:selected {
                background-color: rgba(31, 123, 255, 0.28);
                border: 1px solid #ff3b5c;
            }
            QComboBox {
                background-color: #0c1424;
                border: 1px solid #1f7bff;
                border-radius: 6px;
                padding: 5px 10px;
                color: #e6f2ff;
            }
            QPushButton {
                background-color: #10203a;
                border: 1px solid #1f7bff;
                border-radius: 6px;
                padding: 7px 16px;
                color: #e6f2ff;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #173056;
            }
            QPushButton#AllowBtn {
                background-color: #153462;
                border: 1px solid #00d2ff;
            }
            QPushButton#AllowBtn:hover {
                border-color: #ff3b5c;
                background-color: #1d447d;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        title = QLabel("ROCKET VISION — Allow Screen Access?")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #56c8ff;")
        root.addWidget(title)

        privacy_box = QFrame()
        privacy_box.setStyleSheet(
            "background-color: rgba(255, 59, 92, 0.08);"
            "border: 1px solid rgba(255, 59, 92, 0.45);"
            "border-radius: 6px; padding: 8px;"
        )
        p_lay = QVBoxLayout(privacy_box)
        p_lay.setContentsMargins(8, 6, 8, 6)
        privacy_lbl = QLabel(
            "Privacy & Security:\n"
            "• A visible LIVE badge stays on screen whenever Rocket can see it.\n"
            "• Frames stay in RAM only — nothing is saved or recorded to disk.\n"
            "• Sensitive windows/passwords are redacted; Stop ends capture immediately."
        )
        privacy_lbl.setWordWrap(True)
        privacy_lbl.setStyleSheet("font-size: 12px; color: #ffd4dc;")
        p_lay.addWidget(privacy_lbl)
        root.addWidget(privacy_box)

        mid = QHBoxLayout()
        mid.setSpacing(12)

        left_col = QVBoxLayout()
        src_hdr = QHBoxLayout()
        src_lbl = QLabel("Choose screen or window to share:")
        src_lbl.setStyleSheet("font-weight: bold; font-size: 12px;")
        src_hdr.addWidget(src_lbl)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setFixedWidth(84)
        refresh_btn.clicked.connect(self._populate_sources)
        src_hdr.addWidget(refresh_btn)
        left_col.addLayout(src_hdr)

        self.source_list = QListWidget()
        self.source_list.currentRowChanged.connect(self._on_source_changed)
        left_col.addWidget(self.source_list, stretch=1)
        mid.addLayout(left_col, stretch=3)

        right_col = QVBoxLayout()
        prev_hdr = QLabel("Live Preview:")
        prev_hdr.setStyleSheet("font-weight: bold; font-size: 12px;")
        right_col.addWidget(prev_hdr)

        self.preview_lbl = QLabel("Preview unavailable")
        self.preview_lbl.setAlignment(Qt.AlignCenter)
        self.preview_lbl.setFixedSize(230, 140)
        self.preview_lbl.setStyleSheet(
            "background-color: #050912; border: 1px solid #294c80; "
            "border-radius: 6px; color: #7e97bd; font-size: 11px;"
        )
        right_col.addWidget(self.preview_lbl)

        qual_hdr = QLabel("Visual Quality Preset:")
        qual_hdr.setStyleSheet("font-weight: bold; font-size: 12px; margin-top: 6px;")
        right_col.addWidget(qual_hdr)

        self.quality_combo = QComboBox()
        for q_key in ("low", "balanced", "high"):
            self.quality_combo.addItem(_QUALITY_DESCRIPTIONS[q_key], userData=q_key)
        idx = self.quality_combo.findData(self.selected_quality)
        if idx >= 0:
            self.quality_combo.setCurrentIndex(idx)
        self.quality_combo.currentIndexChanged.connect(self._on_quality_changed)
        right_col.addWidget(self.quality_combo)
        right_col.addStretch(1)

        mid.addLayout(right_col, stretch=2)
        root.addLayout(mid, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        self.allow_btn = QPushButton("Allow & Start Vision")
        self.allow_btn.setObjectName("AllowBtn")
        self.allow_btn.clicked.connect(self._accept_selection)
        btn_row.addWidget(self.allow_btn)
        root.addLayout(btn_row)

    def _populate_sources(self) -> None:
        self.source_list.clear()
        self._sources = []
        if self._capture is not None:
            try:
                self._sources = list(
                    self._capture.list_capture_sources(self._win_ctrl) or []
                )
            except Exception:
                self._sources = []

        if not self._sources:
            item = QListWidgetItem("Screen 1 (Primary Display)")
            item.setData(Qt.UserRole, ("monitor:1", "Screen 1 (Primary Display)"))
            self.source_list.addItem(item)
            self.source_list.setCurrentRow(0)
            return

        for src in self._sources:
            kind_tag = "[Monitor]" if getattr(src, "kind", "") == "monitor" else "[Window]"
            dims = ""
            if getattr(src, "width", 0) and getattr(src, "height", 0):
                dims = f" ({src.width}x{src.height})"
            text = f"{kind_tag} {src.label}{dims}"
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, (src.source_id, src.label))
            self.source_list.addItem(item)

        self.source_list.setCurrentRow(0)
        QTimer.singleShot(40, self._refresh_preview)

    def _on_source_changed(self, row: int) -> None:
        if row < 0:
            return
        item = self.source_list.item(row)
        if item is None:
            return
        data = item.data(Qt.UserRole)
        if data:
            self.selected_source_id, self.selected_source_label = data
        self._refresh_preview()

    def _on_quality_changed(self, _idx: int) -> None:
        data = self.quality_combo.currentData()
        if data:
            self.selected_quality = str(data)

    def _refresh_preview(self) -> None:
        if self._capture is None:
            return
        try:
            png_bytes = self._capture.capture_thumbnail_png(
                self.selected_source_id,
                max_w=220,
                max_h=128,
                window_controller=self._win_ctrl,
            )
        except Exception:
            png_bytes = None
        if not png_bytes:
            self.preview_lbl.setPixmap(QPixmap())
            self.preview_lbl.setText("Preview paused\n(display locked/sleeping)")
            return
        pix = QPixmap()
        if pix.loadFromData(png_bytes, "PNG"):
            self.preview_lbl.setText("")
            self.preview_lbl.setPixmap(
                pix.scaled(
                    220,
                    128,
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation,
                )
            )

    def _accept_selection(self) -> None:
        self._on_quality_changed(self.quality_combo.currentIndex())
        self.accept()
