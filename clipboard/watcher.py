"""Linux clipboard watcher: polls QClipboard and emits a signal on change."""

from __future__ import annotations

import hashlib

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QClipboard, QGuiApplication, QImage

from ui.log_bus import LogBus

_log = LogBus.instance


class ClipboardWatcher(QObject):
    """Polls the system clipboard at a fixed interval.

    Emits ``changed(content_type, data)`` when the clipboard content changes:
      - content_type == "text"  → data is str
      - content_type == "image" → data is QImage
      - content_type == "urls"  → data is list[str]  (file URIs)
    """

    changed = Signal(str, object)

    def __init__(self, poll_interval_ms: int = 500, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._interval = poll_interval_ms
        self._last_hash: str = ""
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)

    def start(self) -> None:
        _log().log(f"ClipboardWatcher: started (poll interval {self._interval}ms)")
        self._timer.start(self._interval)

    def stop(self) -> None:
        _log().log("ClipboardWatcher: stopped")
        self._timer.stop()

    def set_interval(self, ms: int) -> None:
        self._interval = ms
        if self._timer.isActive():
            self._timer.setInterval(ms)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _poll(self) -> None:
        clipboard: QClipboard = QGuiApplication.clipboard()
        mime = clipboard.mimeData()
        if mime is None:
            return

        content_type, data, digest = self._extract(mime)
        if digest and digest != self._last_hash:
            self._last_hash = digest
            if content_type:
                _log().log(f"ClipboardWatcher: change detected — type={content_type}")
                self.changed.emit(content_type, data)

    @staticmethod
    def _extract(mime) -> tuple[str, object, str]:
        """Return (type, data, hash) for the current mime data."""
        if mime.hasImage():
            image: QImage = mime.imageData()
            if image and not image.isNull():
                # Build a cheap hash from image dimensions + a fixed-size sample
                # of the raw pixels.  Copying the full bitmap (potentially 30+ MB
                # for a 4K screenshot) on every poll tick would stall the main
                # thread; sampling ~4 KB is sufficient for reliable change detection.
                bits = image.bits()
                total = len(bits)
                step = max(1, total // 1024)  # ~1024 samples regardless of image size
                sample = bytes(bits[i] for i in range(0, total, step))
                header = f"{image.width()}x{image.height()}x{total}".encode()
                digest = hashlib.md5(header + sample).hexdigest()
                return "image", image, digest

        if mime.hasUrls():
            urls = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
            if urls:
                digest = hashlib.md5("|".join(urls).encode()).hexdigest()
                return "urls", urls, digest

        if mime.hasText():
            text = mime.text()
            if text:
                digest = hashlib.md5(text.encode()).hexdigest()
                return "text", text, digest

        return "", None, ""
