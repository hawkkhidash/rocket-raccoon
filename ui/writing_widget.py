"""Dedicated Universal Writing Studio editor for long-form writing, editing, copying, regenerating & exporting."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class WritingStudioWidget(QWidget):
    """Clean futuristic writing editor with Edit, Copy, Select All, Regenerate, Quick Refine & Export."""

    regenerate_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._last_prompt = ""
        self._build_ui()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        # Prompt / Quick-Write bar
        prompt_row = QHBoxLayout()
        prompt_row.setSpacing(8)
        self.prompt_edit = QLineEdit()
        self.prompt_edit.setMinimumHeight(34)
        self.prompt_edit.setPlaceholderText(
            "What should Rocket write? (e.g., 'Write a formal leave email to my teacher', 'Write a short story...')"
        )
        self.prompt_edit.returnPressed.connect(self._on_regenerate)

        self.write_go_btn = QPushButton("Write / Regenerate")
        self.write_go_btn.setObjectName("AccentBlueButton")
        self.write_go_btn.setMinimumHeight(34)
        self.write_go_btn.clicked.connect(self._on_regenerate)
        prompt_row.addWidget(self.prompt_edit, 1)
        prompt_row.addWidget(self.write_go_btn)
        lay.addLayout(prompt_row)

        # Quick action & refinement toolbar
        bar = QHBoxLayout()
        bar.setSpacing(8)

        self.doc_title_lbl = QLabel("UNIVERSAL WRITING STUDIO")
        self.doc_title_lbl.setStyleSheet("color: #00E5FF; font-weight: 700; font-size: 12px;")
        bar.addWidget(self.doc_title_lbl)
        bar.addStretch(1)

        self.btn_shorter = QPushButton("Make Shorter")
        self.btn_shorter.setMinimumHeight(30)
        self.btn_shorter.clicked.connect(lambda: self._refine_current("Rewrite this and make it short and concise:"))

        self.btn_pro = QPushButton("Professional")
        self.btn_pro.setMinimumHeight(30)
        self.btn_pro.clicked.connect(lambda: self._refine_current("Rewrite this in a polished, professional tone:"))

        self.btn_simple = QPushButton("Simple English")
        self.btn_simple.setMinimumHeight(30)
        self.btn_simple.clicked.connect(lambda: self._refine_current("Rewrite this in clear, simple English:"))

        self.btn_select_all = QPushButton("Select All")
        self.btn_select_all.setMinimumHeight(30)
        self.btn_select_all.clicked.connect(self.select_all_text)

        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setObjectName("PrimaryButton")
        self.btn_copy.setMinimumHeight(30)
        self.btn_copy.clicked.connect(self.copy_text)

        self.btn_export = QPushButton("Save / Export")
        self.btn_export.setObjectName("AccentBlueButton")
        self.btn_export.setMinimumHeight(30)
        self.btn_export.clicked.connect(self.export_document)

        self.btn_clear = QPushButton("Clear")
        self.btn_clear.setMinimumHeight(30)
        self.btn_clear.clicked.connect(self.clear_document)

        for b in (
            self.btn_shorter,
            self.btn_pro,
            self.btn_simple,
            self.btn_select_all,
            self.btn_copy,
            self.btn_export,
            self.btn_clear,
        ):
            bar.addWidget(b)
        lay.addLayout(bar)

        # Clean editable long-form writing canvas
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText(
            "Ask Rocket to write anything — emails, letters, essays, stories, poems, scripts, reports, "
            "school assignments, summaries, or social posts — and it will appear here ready to edit, copy, or export."
        )
        font = QFont("Segoe UI", 11)
        self.editor.setFont(font)
        self.editor.setStyleSheet(
            "QPlainTextEdit { background-color: rgba(6, 15, 30, 0.92); color: #ECF6FF; "
            "border: 1px solid rgba(0, 217, 255, 0.42); border-radius: 10px; padding: 14px; "
            "selection-background-color: #087BFF; }"
        )
        self.editor.textChanged.connect(self._update_stats)
        lay.addWidget(self.editor, 1)

        # Footer status & word count
        foot = QHBoxLayout()
        self.stats_lbl = QLabel("0 words | 0 characters")
        self.stats_lbl.setStyleSheet("color: #8F9BB3; font-size: 11px;")
        self.action_status_lbl = QLabel("Ready to write.")
        self.action_status_lbl.setStyleSheet("color: #2EE59D; font-size: 11px; font-weight: 600;")
        foot.addWidget(self.stats_lbl)
        foot.addStretch(1)
        foot.addWidget(self.action_status_lbl)
        lay.addLayout(foot)

    def set_document(self, title: str, prompt: str, content: str) -> None:
        self._last_prompt = (prompt or "").strip()
        if self._last_prompt:
            self.prompt_edit.setText(self._last_prompt)
        self.doc_title_lbl.setText((title or "WRITING STUDIO").upper())
        self.editor.setPlainText(content or "")
        self.action_status_lbl.setStyleSheet("color: #2EE59D; font-size: 11px; font-weight: 600;")
        self.action_status_lbl.setText("Draft ready — you can edit, copy, regenerate, or export.")
        self._update_stats()

    def _update_stats(self) -> None:
        txt = self.editor.toPlainText()
        words = len(txt.split()) if txt.strip() else 0
        self.stats_lbl.setText(f"{words} words | {len(txt)} characters")

    def select_all_text(self) -> None:
        self.editor.setFocus()
        self.editor.selectAll()
        self.action_status_lbl.setStyleSheet("color: #00D9FF; font-size: 11px; font-weight: 600;")
        self.action_status_lbl.setText("Selected all text.")

    def copy_text(self) -> None:
        cursor = self.editor.textCursor()
        txt = cursor.selectedText().replace("\u2029", "\n") if cursor.hasSelection() else self.editor.toPlainText()
        if not txt.strip():
            self.action_status_lbl.setStyleSheet("color: #FFB020; font-size: 11px; font-weight: 600;")
            self.action_status_lbl.setText("Nothing to copy yet.")
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(txt)
        self.action_status_lbl.setStyleSheet("color: #2EE59D; font-size: 11px; font-weight: 600;")
        self.action_status_lbl.setText("Copied to clipboard!")

    def _on_regenerate(self) -> None:
        p = self.prompt_edit.text().strip() or self._last_prompt
        if not p:
            self.action_status_lbl.setStyleSheet("color: #FFB020; font-size: 11px; font-weight: 600;")
            self.action_status_lbl.setText("Type what you want Rocket to write above.")
            return
        self._last_prompt = p
        self.action_status_lbl.setStyleSheet("color: #00D9FF; font-size: 11px; font-weight: 600;")
        self.action_status_lbl.setText("Writing draft...")
        self.regenerate_requested.emit(p)

    def _refine_current(self, instruction: str) -> None:
        txt = self.editor.toPlainText().strip()
        if not txt:
            self._on_regenerate()
            return
        self.action_status_lbl.setStyleSheet("color: #00D9FF; font-size: 11px; font-weight: 600;")
        self.action_status_lbl.setText("Refining draft...")
        self.regenerate_requested.emit(f"{instruction}\n\n{txt}")

    def export_document(self, file_path: str | None = None) -> bool:
        txt = self.editor.toPlainText()
        if not txt.strip():
            self.action_status_lbl.setStyleSheet("color: #FFB020; font-size: 11px; font-weight: 600;")
            self.action_status_lbl.setText("Editor is empty — nothing to save.")
            return False
        if not file_path:
            default_dir = str(Path.home() / "Documents")
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "Save Written Document",
                str(Path(default_dir) / "rocket_draft.txt"),
                "Text Files (*.txt);;Markdown Files (*.md);;All Files (*.*)",
            )
            file_path = chosen
        if not file_path:
            return False
        try:
            Path(file_path).write_text(txt, encoding="utf-8")
            self.action_status_lbl.setStyleSheet("color: #2EE59D; font-size: 11px; font-weight: 600;")
            self.action_status_lbl.setText(f"Saved to {Path(file_path).name}")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "Save Error", f"Could not save file: {exc}")
            return False

    def clear_document(self) -> None:
        self.editor.clear()
        self.action_status_lbl.setStyleSheet("color: #8F9BB3; font-size: 11px;")
        self.action_status_lbl.setText("Editor cleared.")
