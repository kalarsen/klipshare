"""Linux application: watches clipboard and writes to shared folder."""

from __future__ import annotations

from PySide6.QtCore import QObject, Slot
from PySide6.QtWidgets import QApplication

from clipboard.watcher import ClipboardWatcher
from config.store import ConfigStore
from folder.writer import FolderWriter
from ui.settings_dialog import SettingsDialog
from ui.tray import KlipTray


class LinuxApp(QObject):
    """Sender side: clipboard → shared folder."""

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._config = ConfigStore()

        self._writer = FolderWriter(self._config.get("output_folder"))
        self._watcher = ClipboardWatcher(
            poll_interval_ms=self._config.get("poll_interval_ms")
        )
        self._tray = KlipTray(app, on_settings=self._open_settings, parent=self)

        self._watcher.changed.connect(self._on_clipboard_changed)
        self._watcher.start()

        output_folder = self._config.get("output_folder")
        if not output_folder:
            # Prompt for settings on first run
            self._open_settings()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    @Slot(str, object)
    def _on_clipboard_changed(self, content_type: str, data: object) -> None:
        if content_type == "text":
            self._writer.write_text(data)
        elif content_type == "image":
            self._writer.write_image(data)
        elif content_type == "urls":
            self._writer.write_files(data)

        if self._config.get("show_notifications"):
            label = {"text": "text", "image": "image", "urls": "file(s)"}.get(
                content_type, content_type
            )
            self._tray.set_active(True, f"Klipshare — sent {label}")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self._config)
        if dlg.exec():
            self._writer.set_folder(self._config.get("output_folder"))
            self._watcher.set_interval(self._config.get("poll_interval_ms"))

    def shutdown(self) -> None:
        self._watcher.stop()
