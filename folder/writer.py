"""Linux folder writer: serializes clipboard content to the shared folder atomically."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

from PySide6.QtGui import QImage

from ui.log_bus import LogBus

_log = LogBus.instance


class FolderWriter:
    """Writes clipboard content to a shared folder using atomic rename."""

    def __init__(self, folder: str, on_error: Callable[[Exception], None] | None = None) -> None:
        self._folder = Path(folder) if folder else None
        self._on_error = on_error

    def set_folder(self, folder: str) -> None:
        self._folder = Path(folder) if folder else None
        _log().log(f"FolderWriter: folder set to '{self._folder}'")

    # ------------------------------------------------------------------
    # Public write methods
    # ------------------------------------------------------------------

    def write_text(self, text: str) -> None:
        if not self.is_accessible():
            _log().log("FolderWriter: write_text skipped — folder not ready")
            return
        data = text.encode("utf-8")
        _log().log(f"FolderWriter: writing text ({len(data)} bytes)")
        self._write_atomic("klip.txt", data, content_type="text", mime="text/plain")

    def write_image(self, image: QImage) -> None:
        if not self.is_accessible():
            _log().log("FolderWriter: write_image skipped — folder not ready")
            return
        buf = BytesIO()
        # Convert QImage → PNG bytes via Pillow
        from PIL import Image as PilImage
        width, height = image.width(), image.height()
        image = image.convertToFormat(QImage.Format.Format_RGBA8888)
        ptr = image.bits()
        pil = PilImage.frombytes("RGBA", (width, height), bytes(ptr))
        pil.save(buf, format="PNG")
        data = buf.getvalue()
        _log().log(f"FolderWriter: writing image ({width}x{height}, {len(data)} bytes)")
        self._write_atomic("klip.png", data, content_type="image", mime="image/png")

    def write_files(self, paths: list[str]) -> None:
        """Copy the first file into the shared folder (keep original name)."""
        if not self.is_accessible() or not paths:
            _log().log("FolderWriter: write_files skipped — folder not ready or no paths")
            return
        src = Path(paths[0])
        if not src.exists():
            _log().log(f"FolderWriter: source file not found: {src}")
            return
        dest_name = "klip" + src.suffix
        dest_tmp = self._folder / (dest_name + ".tmp")
        dest_final = self._folder / dest_name
        try:
            shutil.copy2(src, dest_tmp)
            dest_tmp.rename(dest_final)
        except OSError as exc:
            _log().log(f"FolderWriter: write_files failed — {exc}")
            self._notify_error(exc)
            return
        _log().log(f"FolderWriter: wrote file {src.name} as {dest_name}")
        self._write_meta(
            dest_name,
            content_type="file",
            mime="application/octet-stream",
            original_name=src.name,
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def is_accessible(self) -> bool:
        """Return True if the folder exists and is writable."""
        return (
            self._folder is not None
            and self._folder.is_dir()
            and os.access(self._folder, os.W_OK)
        )

    def _notify_error(self, exc: Exception) -> None:
        if self._on_error is not None:
            self._on_error(exc)

    def _write_atomic(self, filename: str, data: bytes, content_type: str, mime: str) -> None:
        tmp = self._folder / (filename + ".tmp")
        final = self._folder / filename
        try:
            tmp.write_bytes(data)
            tmp.rename(final)
        except OSError as exc:
            _log().log(f"FolderWriter: write failed — {exc}")
            self._notify_error(exc)
            return
        self._write_meta(filename, content_type=content_type, mime=mime)

    def _write_meta(
        self, filename: str, content_type: str, mime: str, original_name: str = ""
    ) -> None:
        meta = {
            "type": content_type,
            "mime": mime,
            "file": filename,
            "original_name": original_name,
        }
        meta_tmp = self._folder / "klip.meta.tmp"
        meta_final = self._folder / "klip.meta"
        try:
            meta_tmp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            meta_tmp.rename(meta_final)
        except OSError as exc:
            _log().log(f"FolderWriter: meta write failed — {exc}")
            self._notify_error(exc)
