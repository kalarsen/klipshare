"""Folder watcher: monitors the shared folder and emits signals on new content.

Uses PollingObserver so it works reliably on SMB/network mounts where
filesystem event APIs (FSEvents on macOS, inotify on Linux) are unavailable.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers.polling import PollingObserver

from ui.log_bus import LogBus

_log = LogBus.instance


class _Handler(FileSystemEventHandler):
    def __init__(self, callback) -> None:
        super().__init__()
        self._callback = callback

    def on_created(self, event: FileSystemEvent) -> None:
        self._handle(event)

    def on_modified(self, event: FileSystemEvent) -> None:
        self._handle(event)

    def _handle(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        path = Path(event.src_path)
        # Only react to the meta file — ensures both content + meta are written
        if path.name == "klip.meta":
            _log().log(f"Watcher: event on {path.name} ({event.event_type})")
            self._callback(path.parent)


class FolderWatcher(QObject):
    """Watches a folder for new klip content written by the Linux sender.

    Emits ``content_received(content_type, data)`` where:
      - content_type == "text"  → data is str
      - content_type == "image" → data is bytes (raw PNG file bytes)
      - content_type == "file"  → data is str (absolute path to the local file)

    Note: image data is emitted as raw bytes (not QImage) because QImage must
    only be constructed on the Qt main thread.  Receivers should create the
    QImage themselves on the main thread.
    """

    content_received = Signal(str, object)

    # Poll the shared folder every second — fast enough for clipboard sync
    # and works on all filesystem types including SMB.
    POLL_INTERVAL_S = 1.0

    # Seconds to wait for the PollingObserver thread to exit on stop().
    _JOIN_TIMEOUT_S = 5.0

    def __init__(self, folder: str = "", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._folder = Path(folder) if folder else None
        self._observer: PollingObserver | None = None

    def set_folder(self, folder: str) -> None:
        was_running = self._observer is not None and self._observer.is_alive()
        self.stop()
        self._folder = Path(folder) if folder else None
        _log().log(f"Watcher: folder set to '{self._folder}'")
        if was_running and self._folder:
            self.start()

    def start(self) -> None:
        if not self._folder:
            _log().log("Watcher: no folder configured — not starting")
            return
        if not self._folder.is_dir():
            _log().log(f"Watcher: folder does not exist or is not a directory: {self._folder}")
            return
        handler = _Handler(self._on_new_content)
        self._observer = PollingObserver(timeout=self.POLL_INTERVAL_S)
        self._observer.schedule(handler, str(self._folder), recursive=False)
        self._observer.start()
        _log().log(
            f"Watcher: started polling '{self._folder}' "
            f"every {self.POLL_INTERVAL_S:.0f}s (PollingObserver)"
        )

    def stop(self) -> None:
        if self._observer:
            _log().log("Watcher: stopping observer")
            self._observer.stop()
            self._observer.join(timeout=self._JOIN_TIMEOUT_S)
            if self._observer.is_alive():
                _log().log("Watcher: observer thread did not stop within timeout — continuing")
            self._observer = None

    def is_accessible(self) -> bool:
        """Return True if the watched folder exists and is readable."""
        return (
            self._folder is not None
            and self._folder.is_dir()
            and os.access(self._folder, os.R_OK)
        )

    # ------------------------------------------------------------------
    # Internal (called from PollingObserver thread)
    # ------------------------------------------------------------------

    def _on_new_content(self, folder: Path) -> None:
        meta_path = folder / "klip.meta"
        try:
            raw = meta_path.read_text(encoding="utf-8")
            meta = json.loads(raw)
        except OSError as exc:
            _log().log(f"Watcher: could not read klip.meta — {exc}")
            return
        except json.JSONDecodeError as exc:
            _log().log(f"Watcher: klip.meta is not valid JSON — {exc}")
            return

        content_type = meta.get("type", "")
        filename = meta.get("file", "")
        content_path = folder / filename
        _log().log(f"Watcher: meta type={content_type!r} file={filename!r}")

        if content_type == "text":
            try:
                text = content_path.read_text(encoding="utf-8")
                _log().log(f"Watcher: emitting text ({len(text)} chars)")
                self.content_received.emit("text", text)
            except OSError as exc:
                _log().log(f"Watcher: could not read text content — {exc}")

        elif content_type == "image":
            # Read the raw PNG bytes on the background thread.
            # The receiver must construct QImage on the main thread.
            try:
                image_bytes = content_path.read_bytes()
                _log().log(f"Watcher: emitting image bytes ({len(image_bytes)} bytes)")
                self.content_received.emit("image", image_bytes)
            except OSError as exc:
                _log().log(f"Watcher: could not read image content — {exc}")

        elif content_type == "file":
            if content_path.exists():
                _log().log(f"Watcher: emitting file path {content_path}")
                self.content_received.emit("file", str(content_path))
            else:
                _log().log(f"Watcher: file not found: {content_path}")

        else:
            _log().log(f"Watcher: unknown content type {content_type!r} — ignoring")
