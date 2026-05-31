"""Linux folder writer: serializes clipboard content to the shared folder atomically.

All public write methods and is_accessible() are non-blocking — they submit work
to a single-threaded executor so the Qt main thread is never stalled by network I/O.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from ui.log_bus import LogBus

_log = LogBus.instance


class FolderWriter(QObject):
    """Writes clipboard content to a shared folder using atomic rename.

    All I/O runs on a dedicated background thread so the Qt event loop is never
    blocked by slow SMB/network operations.
    """

    # Emitted on the main thread when a write fails.
    error = Signal(Exception)

    def __init__(
        self,
        folder: str,
        on_error: Callable[[Exception], None] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._folder = Path(folder) if folder else None
        # Single-threaded executor: writes are serialized, no concurrent file ops.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="klip-writer")
        # Separate executor for health checks so a blocking SMB stat never
        # stalls the write queue.
        self._health_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="klip-health")
        if on_error is not None:
            self.error.connect(on_error)

    def set_folder(self, folder: str) -> None:
        self._folder = Path(folder) if folder else None
        _log().log(f"FolderWriter: folder set to '{self._folder}'")

    # ------------------------------------------------------------------
    # Public write methods — all non-blocking, submitted to worker thread
    # ------------------------------------------------------------------

    def write_text(self, text: str) -> None:
        self._executor.submit(self._write_text_bg, text)

    def write_image(self, image: QImage) -> None:
        # Convert QImage → raw bytes on the main thread (safe, fast) before
        # handing off to the worker, which does the slow PNG compression + write.
        image = image.convertToFormat(QImage.Format.Format_RGBA8888)
        width, height = image.width(), image.height()
        # bits() returns a memoryview; copy it immediately while still on main thread.
        raw_bytes = bytes(image.bits())
        self._executor.submit(self._write_image_bg, raw_bytes, width, height)

    def write_files(self, paths: list[str]) -> None:
        self._executor.submit(self._write_files_bg, paths)

    def is_accessible_async(self, callback: Callable[[bool], None]) -> None:
        """Submit an is_accessible check; invoke callback(result) on the health thread.

        Uses a dedicated executor so a blocking SMB stat never stalls the write queue.
        The caller is responsible for posting the result back to the main thread
        if needed (see app_linux.py which uses a Signal for this).
        """
        self._health_executor.submit(self._check_accessible_bg, callback)

    # ------------------------------------------------------------------
    # Background (worker thread) implementations
    # ------------------------------------------------------------------

    def _write_text_bg(self, text: str) -> None:
        if not self._wait_for_accessible():
            return
        data = text.encode("utf-8")
        _log().log(f"FolderWriter: writing text ({len(data)} bytes)")
        self._write_atomic("klip.txt", data, content_type="text", mime="text/plain")

    def _write_image_bg(self, raw_bytes: bytes, width: int, height: int) -> None:
        if not self._wait_for_accessible():
            return
        buf = BytesIO()
        from PIL import Image as PilImage
        pil = PilImage.frombytes("RGBA", (width, height), raw_bytes)
        pil.save(buf, format="PNG")
        data = buf.getvalue()
        _log().log(f"FolderWriter: writing image ({width}x{height}, {len(data)} bytes)")
        self._write_atomic("klip.png", data, content_type="image", mime="image/png")

    def _write_files_bg(self, paths: list[str]) -> None:
        """Copy the first file into the shared folder (keep original name)."""
        if not paths or not self._wait_for_accessible():
            _log().log("FolderWriter: write_files skipped — no paths or folder not ready")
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

    def _check_accessible_bg(self, callback: Callable[[bool], None]) -> None:
        result = self._is_accessible()
        callback(result)

    # ------------------------------------------------------------------
    # Internal helpers (safe to call from worker thread)
    # ------------------------------------------------------------------

    def _wait_for_accessible(self, retry_delay: float = 2.0) -> bool:
        """Return True if the folder is accessible, retrying once after *retry_delay* seconds.

        If still inaccessible after the retry, emits the error signal and returns False
        so the tray turns red and the write is dropped cleanly.
        """
        if self._is_accessible():
            return True
        _log().log(f"FolderWriter: folder not ready — retrying in {retry_delay}s")
        time.sleep(retry_delay)
        if self._is_accessible():
            _log().log("FolderWriter: folder ready after retry")
            return True
        _log().log("FolderWriter: folder still not ready after retry — dropping write")
        self._notify_error(
            OSError(f"Output folder is not accessible: {self._folder}")
        )
        return False

    def _is_accessible(self) -> bool:
        """Return True if the folder exists and is writable. Runs on worker thread."""
        return (
            self._folder is not None
            and self._folder.is_dir()
            and os.access(self._folder, os.W_OK)
        )

    # Keep the synchronous public method for any callers that need it
    # (e.g. initial setup checks where blocking is acceptable).
    def is_accessible(self) -> bool:
        """Synchronous accessibility check. Do NOT call from the main thread."""
        return self._is_accessible()

    def shutdown(self) -> None:
        """Shut down both executors. Call during application teardown."""
        self._executor.shutdown(wait=False)
        self._health_executor.shutdown(wait=False)

    def _notify_error(self, exc: Exception) -> None:
        # Signal emission is thread-safe in Qt — it will be queued to the main thread.
        self.error.emit(exc)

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
