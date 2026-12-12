"""Modal confirmation dialog and thread-safe confirmation bridge for sensitive actions."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tools.permissions import ConfirmationRequest


class ConfirmActionDialog(QDialog):
    """Explicit user approval dialog for destructive, bulk, overwrite, or sensitive ops."""

    def __init__(self, req: ConfirmationRequest, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Rocket Raccoon — Action Confirmation")
        self.setMinimumWidth(480)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        top_row = QHBoxLayout()
        risk_lbl = QLabel(f"RISK: {req.risk_level.upper()}")
        if req.risk_level == "high":
            risk_lbl.setStyleSheet(
                "background:#3A1620; color:#FF4D6D; border:1px solid #FF4D6D; "
                "border-radius:6px; padding:3px 8px; font-weight:700; font-size:11px;"
            )
        elif req.risk_level == "medium":
            risk_lbl.setStyleSheet(
                "background:#332613; color:#FFB020; border:1px solid #FFB020; "
                "border-radius:6px; padding:3px 8px; font-weight:700; font-size:11px;"
            )
        else:
            risk_lbl.setStyleSheet(
                "background:#132B38; color:#00D4FF; border:1px solid #00D4FF; "
                "border-radius:6px; padding:3px 8px; font-weight:700; font-size:11px;"
            )
        title_lbl = QLabel(req.title)
        title_lbl.setStyleSheet("font-size:16px; font-weight:700;")
        top_row.addWidget(title_lbl, 1)
        top_row.addWidget(risk_lbl)
        layout.addLayout(top_row)

        summary_lbl = QLabel(req.summary)
        summary_lbl.setWordWrap(True)
        summary_lbl.setStyleSheet("color:#D0D7E5; font-size:13px;")
        layout.addWidget(summary_lbl)

        if req.details:
            details_list = QListWidget()
            details_list.setMaximumHeight(180)
            for item in req.details:
                details_list.addItem(item)
            layout.addWidget(details_list)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        deny_btn = QPushButton("Deny / Cancel")
        deny_btn.setObjectName("DangerButton")
        deny_btn.clicked.connect(self.reject)

        approve_btn = QPushButton("Approve Action")
        approve_btn.setObjectName("PrimaryButton")
        approve_btn.clicked.connect(self.accept)

        btn_row.addWidget(deny_btn)
        btn_row.addWidget(approve_btn)
        layout.addLayout(btn_row)


class ConfirmationBridge(QObject):
    """Marshals ConfirmationRequest calls safely from worker threads to the Qt UI thread."""

    _request_signal = Signal(object, object, object)

    def __init__(self, parent_widget: QWidget) -> None:
        super().__init__(parent_widget)
        self._parent_widget = parent_widget
        self._request_signal.connect(self._show_dialog_on_ui)

    def ask_user(self, req: ConfirmationRequest) -> bool:
        """Called from any thread; blocks safely until user clicks Approve or Deny."""
        if threading.current_thread() is threading.main_thread():
            dlg = ConfirmActionDialog(req, self._parent_widget)
            return dlg.exec() == QDialog.Accepted

        done_evt = threading.Event()
        result_box = [False]
        self._request_signal.emit(req, result_box, done_evt)
        done_evt.wait()
        return result_box[0]

    @Slot(object, object, object)
    def _show_dialog_on_ui(self, req: ConfirmationRequest, result_box: list, done_evt: threading.Event) -> None:
        try:
            dlg = ConfirmActionDialog(req, self._parent_widget)
            result_box[0] = dlg.exec() == QDialog.Accepted
        finally:
            done_evt.set()
