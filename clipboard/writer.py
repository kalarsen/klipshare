"""macOS clipboard writer: writes text, images, or file paths to QClipboard."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QClipboard, QGuiApplication, QImage
from PySide6.QtCore import QMimeData, QUrl


class ClipboardWriter:
    """Writes content to the system clipboard."""

    @staticmethod
    def write_text(text: str) -> None:
        clipboard: QClipboard = QGuiApplication.clipboard()
        clipboard.setText(text)

    @staticmethod
    def write_image(image: QImage) -> None:
        clipboard: QClipboard = QGuiApplication.clipboard()
        clipboard.setImage(image)

    @staticmethod
    def write_file(path: str | Path) -> None:
        """Put a file URL on the clipboard so it can be pasted in Finder etc."""
        clipboard: QClipboard = QGuiApplication.clipboard()
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        # Also set the file path as plain text as a fallback
        mime.setText(str(path))
        clipboard.setMimeData(mime)
