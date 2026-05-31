"""macOS application: watches shared folder and writes to clipboard."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from clipboard.writer import ClipboardWriter
from config.store import ConfigStore
from folder.watcher import FolderWatcher
from ui.log_bus import LogBus
from ui.log_window import LogWindow
from ui.settings_dialog import SettingsDialog
from ui.tray import KlipTray

_log = LogBus.instance


class MacApp(QObject):
    """Receiver side: shared folder → clipboard."""

    # Delivers the health-check result from the watcher's polling thread back
    # to the main thread without blocking it.
    _health_result = Signal(bool)

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._config = ConfigStore()
        self._log_window = LogWindow()

        self._watcher = FolderWatcher(self._config.get("watch_folder"))
        self._tray = KlipTray(app, on_settings=self._open_settings, parent=self)

        self._watcher.content_received.connect(self._on_content_received)
        self._watcher.start()

        self._health_result.connect(self._apply_health_result)
        self._health_timer = QTimer(self)
        self._health_timer.setInterval(5000)
        self._health_timer.timeout.connect(self._check_folder_health)
        self._health_timer.start()

        _log().log("MacApp: started")

        watch_folder = self._config.get("watch_folder")
        if not watch_folder:
            self._open_settings()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    @Slot(str, object)
    def _on_content_received(self, content_type: str, data: object) -> None:
        _log().log(f"MacApp: received content type={content_type!r}")
        if content_type == "text":
            ClipboardWriter.write_text(data)
        elif content_type == "image":
            # data is raw PNG bytes from FolderWatcher; construct QImage here on
            # the main thread where Qt GUI operations are safe.
            image = QImage()
            if image.loadFromData(data, "PNG"):
                ClipboardWriter.write_image(image)
            else:
                _log().log("MacApp: failed to decode image bytes into QImage")
        elif content_type == "file":
            ClipboardWriter.write_file(data)

        if self._config.get("show_notifications"):
            label = {"text": "text", "image": "image", "file": "file"}.get(
                content_type, content_type
            )
            self._tray.set_active(True, f"Klipshare — received {label}")
            self._tray.notify("Klipshare", f"Clipboard updated ({label})")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(
            self._config,
            on_show_log=self._log_window.show_and_raise,
        )
        if dlg.exec():
            self._watcher.set_folder(self._config.get("watch_folder"))

    def _check_folder_health(self) -> None:
        """Submit a non-blocking accessibility check to a background thread."""
        from concurrent.futures import ThreadPoolExecutor
        executor = getattr(self, "_health_executor", None)
        if executor is None:
            self._health_executor = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="klip-mac-health"
            )
            executor = self._health_executor
        executor.submit(self._health_check_bg)

    def _health_check_bg(self) -> None:
        result = self._watcher.is_accessible()
        self._health_result.emit(result)

    @Slot(bool)
    def _apply_health_result(self, accessible: bool) -> None:
        if not accessible:
            _log().log("MacApp: watch folder not accessible")
        self._tray.set_error(not accessible)

    def shutdown(self) -> None:
        _log().log("MacApp: shutting down")
        self._health_timer.stop()
        executor = getattr(self, "_health_executor", None)
        if executor is not None:
            executor.shutdown(wait=False)
        self._watcher.stop()
