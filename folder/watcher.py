"""macOS folder watcher: monitors the shared folder and emits signals on new content."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer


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
        name = path.name
        # Only react to the meta file so we process content once both files are present
        if name == "klip.meta" and not name.endswith(".tmp"):
            self._callback(path.parent)


class FolderWatcher(QObject):
    """Watches a folder for new klip content written by the Linux sender.

    Emits ``content_received(content_type, data)`` where:
      - content_type == "text"  → data is str
      - content_type == "image" → data is QImage
      - content_type == "file"  → data is str (absolute path to the local file)
    """

    content_received = Signal(str, object)

    def __init__(self, folder: str = "", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._folder = Path(folder) if folder else None
        self._observer: Observer | None = None

    def set_folder(self, folder: str) -> None:
        was_running = self._observer is not None and self._observer.is_alive()
        self.stop()
        self._folder = Path(folder) if folder else None
        if was_running and self._folder:
            self.start()

    def start(self) -> None:
        if not self._folder or not self._folder.is_dir():
            return
        handler = _Handler(self._on_new_content)
        self._observer = Observer()
        self._observer.schedule(handler, str(self._folder), recursive=False)
        self._observer.start()

    def stop(self) -> None:
        if self._observer:
            self._observer.stop()
            self._observer.join()
            self._observer = None

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _on_new_content(self, folder: Path) -> None:
        meta_path = folder / "klip.meta"
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return

        content_type = meta.get("type", "")
        filename = meta.get("file", "")
        content_path = folder / filename

        if content_type == "text":
            try:
                text = content_path.read_text(encoding="utf-8")
                self.content_received.emit("text", text)
            except OSError:
                pass

        elif content_type == "image":
            image = QImage(str(content_path))
            if not image.isNull():
                self.content_received.emit("image", image)

        elif content_type == "file":
            if content_path.exists():
                self.content_received.emit("file", str(content_path))
