"""Linux application: watches clipboard and writes to shared folder."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from clipboard.watcher import ClipboardWatcher
from config.store import ConfigStore
from folder.writer import FolderWriter
from ui.log_bus import LogBus
from ui.log_window import LogWindow
from ui.settings_dialog import SettingsDialog
from ui.tray import KlipTray

_log = LogBus.instance

_RECOVERY_COOLDOWN_S = 60
_STALE_WRITE_THRESHOLD_S = 180


class LinuxApp(QObject):
    """Sender side: clipboard → shared folder."""

    _health_result = Signal(bool)

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._app = app
        self._config = ConfigStore()
        self._log_window = LogWindow()
        self._last_recovery_ts: float = 0.0

        self._writer = FolderWriter(
            self._config.get("output_folder"),
            parent=self,
        )
        self._writer.error.connect(self._on_folder_error)
        self._writer.write_succeeded.connect(self._on_write_succeeded)

        self._watcher = ClipboardWatcher(
            poll_interval_ms=self._config.get("poll_interval_ms")
        )
        self._tray = KlipTray(
            app,
            on_settings=self._open_settings,
            on_restart=self._restart_app,
            parent=self,
        )

        self._watcher.changed.connect(self._on_clipboard_changed)
        self._watcher.start()

        self._health_result.connect(self._apply_health_result)
        self._health_timer = QTimer(self)
        self._health_timer.setInterval(30_000)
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

    @Slot(str)
    def _on_write_succeeded(self, content_type: str) -> None:
        # Timestamp tracked inside FolderWriter; this slot exists to
        # ensure the signal is wired (signals are cacheable in Qt).
        pass

    @Slot(Exception)
    def _on_folder_error(self, exc: Exception) -> None:
        _log().log(f"LinuxApp: folder error — {exc}")
        self._tray.set_error(True)
        self._recover_mount()

    def _check_folder_health(self) -> None:
        self._writer.is_accessible_async(self._health_result.emit)

    @Slot(bool)
    def _apply_health_result(self, accessible: bool) -> None:
        now = time.monotonic()
        if not accessible:
            _log().log("LinuxApp: output folder not accessible — attempting recovery")
            self._recover_mount()
            self._writer.is_accessible_async(self._apply_health_after_recovery)
        else:
            if (
                now - self._writer.last_successful_ts > _STALE_WRITE_THRESHOLD_S
                and now - self._last_recovery_ts > _RECOVERY_COOLDOWN_S
            ):
                _log().log("LinuxApp: no successful writes for a while — forcing recovery")
                self._recover_mount()
                self._writer.recreate_executors()
        self._tray.set_error(not accessible)

    def _apply_health_after_recovery(self, accessible: bool) -> None:
        if accessible:
            _log().log("LinuxApp: mount recovery succeeded")
            self._tray.set_error(False)
        else:
            _log().log("LinuxApp: mount recovery failed")

    def _recover_mount(self) -> None:
        now = time.monotonic()
        if now - self._last_recovery_ts < _RECOVERY_COOLDOWN_S:
            return
        self._last_recovery_ts = now

        mount_point = Path(self._config.get("output_folder"))
        _log().log(f"LinuxApp: lazy-unmounting {mount_point}")
        try:
            subprocess.run(
                ["sudo", "umount", "-l", str(mount_point)],
                capture_output=True,
                timeout=15,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            _log().log(f"LinuxApp: lazy-umount failed — {exc}")
        _log().log(f"LinuxApp: remounting {mount_point}")
        try:
            subprocess.run(
                ["sudo", "mount", str(mount_point)],
                capture_output=True,
                timeout=30,
                check=True,
            )
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError) as exc:
            _log().log(f"LinuxApp: remount failed — {exc}")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(
            self._config,
            on_show_log=self._log_window.show_and_raise,
        )
        if dlg.exec():
            self._writer.set_folder(self._config.get("output_folder"))
            self._watcher.set_interval(self._config.get("poll_interval_ms"))

    def _restart_app(self) -> None:
        _log().log("LinuxApp: restarting")
        self._app._restart_requested = True
        self._app.quit()

    def shutdown(self) -> None:
        _log().log("LinuxApp: shutting down")
        self._health_timer.stop()
        self._watcher.stop()
        self._writer.shutdown()
