"""Linux application: watches clipboard and writes to shared folder."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Slot
from PySide6.QtWidgets import QApplication

from clipboard.watcher import ClipboardWatcher
from config.store import ConfigStore
from folder.writer import FolderWriter
from ui.log_bus import LogBus
from ui.log_window import LogWindow
from ui.settings_dialog import SettingsDialog
from ui.tray import KlipTray

_log = LogBus.instance


class LinuxApp(QObject):
    """Sender side: clipboard → shared folder."""

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._config = ConfigStore()
        self._log_window = LogWindow()

        self._writer = FolderWriter(
            self._config.get("output_folder"),
            on_error=self._on_folder_error,
        )
        self._watcher = ClipboardWatcher(
            poll_interval_ms=self._config.get("poll_interval_ms")
        )
        self._tray = KlipTray(app, on_settings=self._open_settings, parent=self)

        self._watcher.changed.connect(self._on_clipboard_changed)
        self._watcher.start()

        self._health_timer = QTimer(self)
        self._health_timer.setInterval(5000)
        self._health_timer.timeout.connect(self._check_folder_health)
        self._health_timer.start()

        _log().log("LinuxApp: started")

        output_folder = self._config.get("output_folder")
        if not output_folder:
            self._open_settings()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    @Slot(str, object)
    def _on_clipboard_changed(self, content_type: str, data: object) -> None:
        _log().log(f"LinuxApp: clipboard changed type={content_type!r}")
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

    def _on_folder_error(self, exc: Exception) -> None:
        _log().log(f"LinuxApp: folder error — {exc}")
        self._tray.set_error(True)

    def _check_folder_health(self) -> None:
        accessible = self._writer.is_accessible()
        if not accessible:
            _log().log("LinuxApp: output folder not accessible")
        self._tray.set_error(not accessible)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(
            self._config,
            on_show_log=self._log_window.show_and_raise,
        )
        if dlg.exec():
            self._writer.set_folder(self._config.get("output_folder"))
            self._watcher.set_interval(self._config.get("poll_interval_ms"))

    def shutdown(self) -> None:
        _log().log("LinuxApp: shutting down")
        self._health_timer.stop()
        self._watcher.stop()
