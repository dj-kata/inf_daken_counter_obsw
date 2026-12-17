"""リザルト画像・キャプチャからライバル名を取り込む設定画面。"""

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QMessageBox, QPushButton, QTableWidget, QVBoxLayout, QWidget,
)

from src.result_rival_images import RivalImage, icon_png, rival_rows, same_name


class RivalImageDialog(QDialog):
    def __init__(self, ui, entries, live_result, parent=None):
        super().__init__(parent)
        self.text = ui.rival_images
        self.entries = list(entries)
        self.live_result = live_result
        self.setWindowTitle(self.text.title)
        self.resize(620, 660)
        layout = QVBoxLayout(self)
        hint = QLabel(self.text.hint)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        actions = QHBoxLayout()
        files = QPushButton(self.text.from_files)
        files.clicked.connect(self.add_files)
        actions.addWidget(files)
        self.capture_button = QPushButton(self.text.from_screen)
        self.capture_button.setEnabled(live_result is not None)
        self.capture_button.clicked.connect(self.add_screen)
        actions.addWidget(self.capture_button)
        layout.addLayout(actions)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([self.text.name, self.text.image, ''])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 184)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 116)
        self.table.verticalHeader().setDefaultSectionSize(70)
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QTableWidget.NoSelection)
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    def refresh(self):
        self.table.setRowCount(len(self.entries))
        for row, entry in enumerate(self.entries):
            if self.table.cellWidget(row, 0) is None:
                for col in (0, 1):
                    label = QLabel()
                    label.setAlignment(Qt.AlignCenter)
                    self.table.setCellWidget(row, col, label)
                actions = QWidget()
                buttons = QHBoxLayout(actions)
                choose = QPushButton(self.text.choose)
                choose.clicked.connect(lambda _, i=row: self.choose_image(i))
                buttons.addWidget(choose)
                remove = QPushButton(self.text.remove)
                remove.clicked.connect(lambda _, i=row: self.remove_entry(i))
                buttons.addWidget(remove)
                self.table.setCellWidget(row, 2, actions)
            pixels = entry.mask.astype('uint8') * 255
            h, w = pixels.shape
            image = QImage(pixels.data, w, h, w, QImage.Format_Grayscale8)
            name = self.table.cellWidget(row, 0)
            name.setPixmap(QPixmap.fromImage(image).scaled(w * 2, h * 2))
            icon = self.table.cellWidget(row, 1)
            if entry.png:
                pixmap = QPixmap()
                pixmap.loadFromData(entry.png)
                icon.setPixmap(pixmap.scaledToHeight(64, Qt.SmoothTransformation))
            else:
                icon.setText(self.text.unassigned)

    def add_screen(self):
        before = len(self.entries)
        if self.add_reference(self.live_result()):
            self.show_import_result(before, 0)
        else:
            self.status.setText(self.text.no_panel)

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, self.text.from_files, '', self.text.file_filter)
        if not paths:
            return
        skipped = 0
        before = len(self.entries)
        for path in paths:
            try:
                with Image.open(path) as image:
                    if not self.add_reference(image):
                        skipped += 1
            except (OSError, ValueError, Image.DecompressionBombError):
                skipped += 1
        self.show_import_result(before, skipped)

    def show_import_result(self, before, skipped):
        self.refresh()
        self.status.setText(self.text.imported.format(count=len(self.entries) - before, skipped=skipped))

    def add_reference(self, image):
        rows = list(rival_rows(image))
        if not rows:
            return False
        for _, _, mask in rows:
            if not any(same_name(mask, entry.mask) for entry in self.entries):
                self.entries.append(RivalImage(mask))
        return True

    def choose_image(self, row):
        path, _ = QFileDialog.getOpenFileName(self, self.text.choose, '', self.text.file_filter)
        if not path:
            return
        try:
            with Image.open(path) as image:
                png = icon_png(image)
        except (OSError, ValueError, Image.DecompressionBombError):
            QMessageBox.warning(self, self.text.title, self.text.invalid_image)
            return
        self.entries[row] = RivalImage(self.entries[row].mask, png)
        self.refresh()

    def remove_entry(self, row):
        self.entries.pop(row)
        self.refresh()
