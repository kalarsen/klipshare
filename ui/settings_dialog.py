"""Settings dialog: folder picker and options for both platforms."""

from __future__ import annotations

import sys
from typing import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from config.store import ConfigStore


class SettingsDialog(QDialog):
    """Modal settings dialog.

    On Linux: shows output_folder + poll_interval_ms + show_notifications.
    On macOS:  shows watch_folder + show_notifications.

    Pass ``on_show_log`` to wire up the "View Debug Log" button.
    """

    def __init__(
        self,
        config: ConfigStore,
        on_show_log: Callable | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._on_show_log = on_show_log
        self.setWindowTitle("Klipshare — Settings")
        self.setMinimumWidth(480)
        self._build_ui()

    # ------------------------------------------------------------------
    # Build UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        is_linux = sys.platform.startswith("linux")

        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        # Folder picker
        if is_linux:
            folder_key = "output_folder"
            folder_label = "Output folder (shared mount):"
        else:
            folder_key = "watch_folder"
            folder_label = "Watch folder (shared folder):"

        self._folder_edit = QLineEdit(self._config.get(folder_key) or "")
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(lambda: self._browse(self._folder_edit))

        folder_row = QHBoxLayout()
        folder_row.addWidget(self._folder_edit)
        folder_row.addWidget(browse_btn)
        form.addRow(QLabel(folder_label), folder_row)

        # Poll interval (Linux only)
        self._poll_spin: QSpinBox | None = None
        if is_linux:
            self._poll_spin = QSpinBox()
            self._poll_spin.setRange(100, 5000)
            self._poll_spin.setSingleStep(100)
            self._poll_spin.setSuffix(" ms")
            self._poll_spin.setValue(self._config.get("poll_interval_ms"))
            form.addRow("Clipboard poll interval:", self._poll_spin)

        # Notifications toggle
        self._notif_check = QCheckBox("Show sync notifications")
        self._notif_check.setChecked(self._config.get("show_notifications"))
        form.addRow("", self._notif_check)

        # Debug log button
        if self._on_show_log is not None:
            log_btn = QPushButton("View Debug Log…")
            log_btn.clicked.connect(self._on_show_log)
            form.addRow("", log_btn)

        # Buttons
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._folder_key = folder_key

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _browse(self, edit: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Select folder", edit.text() or ""
        )
        if folder:
            edit.setText(folder)

    def _save(self) -> None:
        self._config.set(self._folder_key, self._folder_edit.text().strip())
        self._config.set("show_notifications", self._notif_check.isChecked())
        if self._poll_spin is not None:
            self._config.set("poll_interval_ms", self._poll_spin.value())
        self.accept()
