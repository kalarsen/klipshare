"""Debug log window: live view of all application log messages."""

from __future__ import annotations

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.log_bus import LogBus


class LogWindow(QWidget):
    """Non-modal window that displays live log messages."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Klipshare — Debug Log")
        self.setMinimumSize(640, 400)
        self._build_ui()
        LogBus.instance().message.connect(self._append)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        self._text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._text.setMaximumBlockCount(2000)
        font = self._text.font()
        font.setFamily("Monospace")
        font.setPointSize(10)
        self._text.setFont(font)
        layout.addWidget(self._text)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._text.clear)
        btn_row.addWidget(clear_btn)
        layout.addLayout(btn_row)

    @Slot(str)
    def _append(self, msg: str) -> None:
        self._text.appendPlainText(msg)
        sb = self._text.verticalScrollBar()
        sb.setValue(sb.maximum())

    def show_and_raise(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
