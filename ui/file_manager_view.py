"""Interactive permission-controlled File Manager panel."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tools.file_manager import FileManager
from tools.permissions import PermissionGuard


class FileManagerView(QWidget):
    """GUI file browser, search, duplicate scanner, and safe folder organizer."""

    def __init__(self, files: FileManager, guard: PermissionGuard, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.files = files
        self.guard = guard
        self.current_dir = str(self.guard.get_allowed_roots()[0]) if self.guard.get_allowed_roots() else str(Path.home())
        self._build_ui()
        self.refresh_directory()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Quick folder bar
        self.roots_row = QHBoxLayout()
        self.roots_row.setSpacing(6)
        self._rebuild_root_buttons()
        root.addLayout(self.roots_row)

        # Search + Sort bar
        bar = QHBoxLayout()
        self.path_label = QLabel(self.current_dir)
        self.path_label.setStyleSheet("color: #00E5FF; font-weight: 600;")
        bar.addWidget(self.path_label, 1)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search filename or keyword...")
        self.search_input.setMaximumWidth(240)
        self.search_input.returnPressed.connect(self.run_search)
        bar.addWidget(self.search_input)

        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self.run_search)
        bar.addWidget(search_btn)

        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["name", "size", "modified"])
        self.sort_combo.currentTextChanged.connect(lambda _: self.refresh_directory())
        bar.addWidget(self.sort_combo)

        up_btn = QPushButton("Up")
        up_btn.clicked.connect(self.go_up)
        bar.addWidget(up_btn)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_directory)
        bar.addWidget(refresh_btn)

        root.addLayout(bar)

        # Action toolbar
        actions = QHBoxLayout()
        new_folder_btn = QPushButton("New Folder")
        new_folder_btn.clicked.connect(self.create_folder_prompt)

        rename_btn = QPushButton("Rename")
        rename_btn.clicked.connect(self.rename_selected)

        read_btn = QPushButton("Read File")
        read_btn.clicked.connect(self.read_selected)

        trash_btn = QPushButton("Move to Trash")
        trash_btn.setObjectName("DangerButton")
        trash_btn.clicked.connect(self.trash_selected)

        dup_btn = QPushButton("Find Duplicates")
        dup_btn.clicked.connect(self.scan_duplicates)

        org_btn = QPushButton("Organize Folder")
        org_btn.setObjectName("AccentBlueButton")
        org_btn.clicked.connect(self.organize_current)

        for b in (new_folder_btn, rename_btn, read_btn, trash_btn, dup_btn, org_btn):
            actions.addWidget(b)
        actions.addStretch(1)
        root.addLayout(actions)

        # Splitter: table + preview pane
        splitter = QSplitter(Qt.Horizontal)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Name", "Type", "Size", "Modified"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 290)
        self.table.setColumnWidth(1, 80)
        self.table.setColumnWidth(2, 95)
        self.table.doubleClicked.connect(self._on_double_click)
        splitter.addWidget(self.table)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Select a file and click 'Read File', or scan duplicates / organize preview...")
        splitter.addWidget(self.preview)
        splitter.setSizes([580, 320])

        root.addWidget(splitter, 1)

    def _rebuild_root_buttons(self) -> None:
        while self.roots_row.count():
            item = self.roots_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for r in self.guard.get_allowed_roots():
            btn = QPushButton(r.name or str(r))
            btn.setStyleSheet("padding: 4px 10px; font-size: 12px;")
            btn.clicked.connect(lambda _c=False, p=str(r): self.open_directory(p))
            self.roots_row.addWidget(btn)
        self.roots_row.addStretch(1)

    def open_directory(self, path: str) -> None:
        self.current_dir = path
        self.refresh_directory()

    def refresh_directory(self) -> None:
        self._rebuild_root_buttons()
        res = self.files.list_directory(self.current_dir, sort_by=self.sort_combo.currentText())
        if not res.get("ok"):
            self.preview.setPlainText(res.get("error", "Unable to open directory."))
            return
        self.current_dir = res["directory"]
        self.path_label.setText(self.current_dir)
        self._populate_items(res.get("items", []))

    def _populate_items(self, items: list[dict]) -> None:
        self.table.setRowCount(len(items))
        for row_idx, item in enumerate(items):
            name_item = QTableWidgetItem(item["name"])
            name_item.setData(Qt.UserRole, item)
            type_item = QTableWidgetItem("Folder" if item["is_dir"] else (item["extension"] or "File"))
            size_item = QTableWidgetItem(item["size_human"])
            mod_item = QTableWidgetItem(item["modified"])
            self.table.setItem(row_idx, 0, name_item)
            self.table.setItem(row_idx, 1, type_item)
            self.table.setItem(row_idx, 2, size_item)
            self.table.setItem(row_idx, 3, mod_item)

    def _selected_item(self) -> dict | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        cell = self.table.item(row, 0)
        return cell.data(Qt.UserRole) if cell else None

    def _on_double_click(self) -> None:
        item = self._selected_item()
        if not item:
            return
        if item["is_dir"]:
            self.open_directory(item["path"])
        else:
            self.read_selected()

    def go_up(self) -> None:
        parent = str(Path(self.current_dir).parent)
        res = self.files.list_directory(parent, sort_by=self.sort_combo.currentText())
        if res.get("ok"):
            self.current_dir = res["directory"]
            self.path_label.setText(self.current_dir)
            self._populate_items(res.get("items", []))
        else:
            self.preview.setPlainText(res.get("error", "Already at allowed root."))

    def run_search(self) -> None:
        q = self.search_input.text().strip()
        if not q:
            self.refresh_directory()
            return
        res = self.files.search_files(query=q, directory=self.current_dir, sort_by=self.sort_combo.currentText())
        if res.get("ok"):
            self.path_label.setText(f"Search '{q}' in {self.current_dir}")
            self._populate_items(res.get("results", []))
        else:
            self.preview.setPlainText(res.get("error", "Search failed."))

    def create_folder_prompt(self) -> None:
        name, ok = QInputDialog.getText(self, "New Folder", "Enter folder name:")
        if not ok or not name.strip():
            return
        target = str(Path(self.current_dir) / name.strip())
        res = self.files.create_folder(target)
        if res.get("ok"):
            self.refresh_directory()
        else:
            QMessageBox.warning(self, "Error", res.get("error", "Could not create folder."))

    def rename_selected(self) -> None:
        item = self._selected_item()
        if not item:
            return
        new_name, ok = QInputDialog.getText(self, "Rename", "New name:", text=item["name"])
        if not ok or not new_name.strip():
            return
        res = self.files.rename_file(item["path"], new_name.strip())
        if res.get("ok"):
            self.refresh_directory()
        else:
            QMessageBox.warning(self, "Rename", res.get("error", "Rename failed."))

    def read_selected(self) -> None:
        item = self._selected_item()
        if not item or item["is_dir"]:
            return
        res = self.files.read_document(item["path"])
        if res.get("ok"):
            self.preview.setPlainText(f"--- {res['name']} ({res['chars']} chars) ---\n\n{res['content']}")
        else:
            self.preview.setPlainText(res.get("error", "Cannot preview this file."))

    def trash_selected(self) -> None:
        item = self._selected_item()
        if not item:
            return
        res = self.files.delete_file(item["path"], permanent=False)
        if res.get("ok"):
            self.refresh_directory()
            self.preview.setPlainText(f"Moved to Recycle Bin: {item['path']}")
        elif not res.get("cancelled"):
            QMessageBox.warning(self, "Delete", res.get("error", "Delete failed."))

    def scan_duplicates(self) -> None:
        res = self.files.find_duplicates(self.current_dir)
        if not res.get("ok"):
            self.preview.setPlainText(res.get("error", "Duplicate scan failed."))
            return
        lines = [
            f"Scanned {res['scanned_files']} files in {res['directory']}",
            f"Duplicate groups: {res['duplicate_groups']} | Reclaimable: {res['reclaimable_space']}\n",
        ]
        for idx, grp in enumerate(res.get("groups", []), 1):
            lines.append(f"Group {idx} ({grp['size_human']}):")
            for p in grp["files"]:
                lines.append(f"  - {p}")
        self.preview.setPlainText("\n".join(lines))

    def organize_current(self) -> None:
        preview = self.files.organize_directory(self.current_dir, execute=False)
        if not preview.get("ok"):
            self.preview.setPlainText(preview.get("error", "Cannot organize directory."))
            return
        if preview.get("total_files", 0) == 0:
            self.preview.setPlainText(preview.get("message", "Nothing to organize."))
            return
        summary_lines = [
            f"Proposed organization for {preview['directory']} ({preview['total_files']} loose files):",
            *(f"  - {cat}: {cnt}" for cat, cnt in preview["summary_by_category"].items()),
            "\nSample moves:",
            *preview.get("sample_moves", []),
        ]
        self.preview.setPlainText("\n".join(summary_lines))
        res = self.files.organize_directory(self.current_dir, execute=True)
        if res.get("ok"):
            self.refresh_directory()
            self.preview.appendPlainText(f"\nOrganized {res['moved_count']} file(s)!")
