"""macOS application: watches shared folder and writes to clipboard."""

from __future__ import annotations

from PySide6.QtCore import QObject, Slot
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from clipboard.writer import ClipboardWriter
from config.store import ConfigStore
from folder.watcher import FolderWatcher
from ui.settings_dialog import SettingsDialog
from ui.tray import KlipTray


class MacApp(QObject):
    """Receiver side: shared folder → clipboard."""

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._config = ConfigStore()

        self._watcher = FolderWatcher(self._config.get("watch_folder"))
        self._tray = KlipTray(app, on_settings=self._open_settings, parent=self)

        self._watcher.content_received.connect(self._on_content_received)
        self._watcher.start()

        watch_folder = self._config.get("watch_folder")
        if not watch_folder:
            # Prompt for settings on first run
            self._open_settings()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    @Slot(str, object)
    def _on_content_received(self, content_type: str, data: object) -> None:
        if content_type == "text":
            ClipboardWriter.write_text(data)
        elif content_type == "image":
            ClipboardWriter.write_image(data)
        elif content_type == "file":
            ClipboardWriter.write_file(data)

        if self._config.get("show_notifications"):
            label = {"text": "text", "image": "image", "file": "file"}.get(
                content_type, content_type
            )
            self._tray.set_active(True, f"Klipshare — received {label}")
            self._tray.notify("Klipshare", f"Clipboard updated ({label})")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self._config)
        if dlg.exec():
            self._watcher.set_folder(self._config.get("watch_folder"))

    def shutdown(self) -> None:
        self._watcher.stop()
