"""Folder watcher: monitors the shared folder and emits signals on new content.

Uses PollingObserver so it works reliably on SMB/network mounts where
filesystem event APIs (FSEvents on macOS, inotify on Linux) are unavailable.

File reads on the shared folder use subprocess calls with timeouts so a hung
mount never blocks a worker thread permanently.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers.polling import PollingObserver

from ui.log_bus import LogBus

_log = LogBus.instance

# Timeouts for subprocess-based I/O on the shared mount (seconds).
_READ_TIMEOUT_S = 5
_ACCESS_TIMEOUT_S = 5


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
        if path.name == "klip.meta":
            _log().log(f"Watcher: event on {path.name} ({event.event_type})")
            self._callback(path.parent)


def _subprocess_read_text(path: Path, timeout: float = _READ_TIMEOUT_S) -> str:
    try:
        result = subprocess.run(
            ["cat", str(path)],
            timeout=timeout, capture_output=True, check=True,
        )
        return result.stdout.decode("utf-8")
    except subprocess.TimeoutExpired:
        raise OSError(f"cat timed out after {timeout}s: {path}")
    except subprocess.CalledProcessError as exc:
        raise OSError(f"cat failed (exit {exc.returncode}): {path}")


def _subprocess_read_bytes(path: Path, timeout: float = _READ_TIMEOUT_S) -> bytes:
    try:
        result = subprocess.run(
            ["cat", str(path)],
            timeout=timeout, capture_output=True, check=True,
        )
        return result.stdout
    except subprocess.TimeoutExpired:
        raise OSError(f"cat timed out after {timeout}s: {path}")
    except subprocess.CalledProcessError as exc:
        raise OSError(f"cat failed (exit {exc.returncode}): {path}")


def _subprocess_exists(path: Path, timeout: float = _ACCESS_TIMEOUT_S) -> bool:
    try:
        subprocess.run(
            ["test", "-e", str(path)],
            timeout=timeout, capture_output=True, check=True,
        )
        return True
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError):
        return False


class FolderWatcher(QObject):
    """Watches a folder for new klip content written by the Linux sender.

    Emits ``content_received(content_type, data)`` where:
      - content_type == "text"  → data is str
      - content_type == "image" → data is bytes (raw PNG file bytes)
      - content_type == "file"  → data is str (absolute path to the local file)
    """

    content_received = Signal(str, object)

    POLL_INTERVAL_S = 1.0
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
        if self._folder is None:
            return False
        try:
            subprocess.run(
                ["test", "-r", str(self._folder)],
                timeout=_ACCESS_TIMEOUT_S, capture_output=True, check=True,
            )
            return True
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError):
            return False

    # ------------------------------------------------------------------
    # Internal (called from PollingObserver thread)
    # ------------------------------------------------------------------

    def _on_new_content(self, folder: Path) -> None:
        meta_path = folder / "klip.meta"
        try:
            raw = _subprocess_read_text(meta_path)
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
                text = _subprocess_read_text(content_path)
                _log().log(f"Watcher: emitting text ({len(text)} chars)")
                self.content_received.emit("text", text)
            except OSError as exc:
                _log().log(f"Watcher: could not read text content — {exc}")

        elif content_type == "image":
            try:
                image_bytes = _subprocess_read_bytes(content_path)
                _log().log(f"Watcher: emitting image bytes ({len(image_bytes)} bytes)")
                self.content_received.emit("image", image_bytes)
            except OSError as exc:
                _log().log(f"Watcher: could not read image content — {exc}")

        elif content_type == "file":
            if _subprocess_exists(content_path):
                _log().log(f"Watcher: emitting file path {content_path}")
                self.content_received.emit("file", str(content_path))
            else:
                _log().log(f"Watcher: file not found: {content_path}")

        else:
            _log().log(f"Watcher: unknown content type {content_type!r} — ignoring")
