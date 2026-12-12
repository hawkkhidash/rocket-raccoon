"""Chat History manager panel: view, switch, create, rename, and delete sessions."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.conversation import ConversationManager
from core.memory import MemoryStore


class ChatHistoryView(QWidget):
    """Sidebar panel for browsing and switching between saved conversation sessions."""

    conversation_selected = Signal(int)
    new_conversation_requested = Signal()

    def __init__(self, conversation: ConversationManager, memory: MemoryStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.conversation = conversation
        self.memory = memory
        self._build_ui()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        top = QHBoxLayout()
        hdr = QLabel("COMMANDS & CONVERSATION HISTORY")
        hdr.setStyleSheet("font-size: 16px; font-weight: 700; color: #00E5FF;")
        top.addWidget(hdr)
        top.addStretch(1)

        new_btn = QPushButton("New Chat")
        new_btn.setObjectName("PrimaryButton")
        new_btn.clicked.connect(self.new_conversation_requested.emit)
        top.addWidget(new_btn)

        open_btn = QPushButton("Load Selected")
        open_btn.setObjectName("AccentBlueButton")
        open_btn.clicked.connect(self.open_selected)
        top.addWidget(open_btn)

        ren_btn = QPushButton("Rename")
        ren_btn.clicked.connect(self.rename_selected)
        top.addWidget(ren_btn)

        del_btn = QPushButton("Delete")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self.delete_selected)
        top.addWidget(del_btn)
        root.addLayout(top)

        splitter = QSplitter(Qt.Horizontal)
        self.session_list = QListWidget()
        self.session_list.currentItemChanged.connect(self._preview_selected)
        self.session_list.itemDoubleClicked.connect(lambda _: self.open_selected())
        splitter.addWidget(self.session_list)

        self.transcript_preview = QPlainTextEdit()
        self.transcript_preview.setReadOnly(True)
        self.transcript_preview.setPlaceholderText("Select a conversation to preview its transcript...")
        splitter.addWidget(self.transcript_preview)
        splitter.setSizes([320, 560])

        root.addWidget(splitter, 1)

    def refresh(self) -> None:
        self.session_list.clear()
        sessions = self.conversation.list_conversations()
        for s in sessions:
            active_tag = " [Active]" if s["id"] == self.conversation.active_conversation_id else ""
            item = QListWidgetItem(f"{s['title']}{active_tag}  ({s['message_count']} msgs)")
            item.setData(Qt.UserRole, int(s["id"]))
            self.session_list.addItem(item)
            if s["id"] == self.conversation.active_conversation_id:
                self.session_list.setCurrentItem(item)

    def _selected_id(self) -> int | None:
        cur = self.session_list.currentItem()
        return int(cur.data(Qt.UserRole)) if cur else None

    def _preview_selected(self) -> None:
        cid = self._selected_id()
        if cid is None:
            self.transcript_preview.clear()
            return
        msgs = self.memory.get_messages(cid, limit=120)
        lines = []
        for m in msgs:
            speaker = "YOU" if m["role"] == "user" else "ROCKET"
            lines.append(f"[{speaker}] ({m['created_at']})\n{m['content']}\n")
        self.transcript_preview.setPlainText("\n".join(lines) or "(Empty conversation)")

    def open_selected(self) -> None:
        cid = self._selected_id()
        if cid is not None:
            self.conversation_selected.emit(cid)

    def rename_selected(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        title, ok = QInputDialog.getText(self, "Rename Session", "Session title:")
        if ok and title.strip():
            self.memory.rename_conversation(cid, title.strip())
            self.refresh()

    def delete_selected(self) -> None:
        cid = self._selected_id()
        if cid is None:
            return
        ans = QMessageBox.question(self, "Delete Session", "Delete this conversation from SQLite history?")
        if ans == QMessageBox.Yes:
            new_active = self.conversation.delete_conversation(cid)
            self.refresh()
            self.conversation_selected.emit(new_active)
