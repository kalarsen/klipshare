"""Linux folder writer: serializes clipboard content to the shared folder atomically.

All public write methods and is_accessible() are non-blocking — they submit work
to a single-threaded executor so the Qt main thread is never stalled by network I/O.

File I/O on the shared (SMB) folder is performed via subprocess calls with
timeouts so that a hung mount never blocks a worker thread permanently.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from ui.log_bus import LogBus

_log = LogBus.instance

# Timeouts for subprocess-based I/O on the shared mount (seconds)
_ACCESS_TIMEOUT_S = 5
_COPY_TIMEOUT_S = 15
_MOVE_TIMEOUT_S = 10

# Local file operations are fast; this is just a safety net.
_LOCAL_IO_TIMEOUT_S = 5


class FolderWriter(QObject):
    """Writes clipboard content to a shared folder using atomic rename.

    All I/O runs on a dedicated background thread so the Qt event loop is never
    blocked by slow SMB/network operations.
    """

    error = Signal(Exception)
    write_succeeded = Signal(str)

    def __init__(
        self,
        folder: str,
        on_error: Callable[[Exception], None] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._folder = Path(folder) if folder else None
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="klip-writer")
        self._health_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="klip-health")
        self._last_successful_ts: float = time.monotonic()
        if on_error is not None:
            self.error.connect(on_error)

    @property
    def last_successful_ts(self) -> float:
        return self._last_successful_ts

    def set_folder(self, folder: str) -> None:
        self._folder = Path(folder) if folder else None
        _log().log(f"FolderWriter: folder set to '{self._folder}'")

    def recreate_executors(self) -> None:
        self._executor.shutdown(wait=False)
        self._health_executor.shutdown(wait=False)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="klip-writer")
        self._health_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="klip-health")
        _log().log("FolderWriter: executors recreated")

    # ------------------------------------------------------------------
    # Public write methods — non-blocking, submitted to worker thread
    # ------------------------------------------------------------------

    def write_text(self, text: str) -> None:
        self._executor.submit(self._write_text_bg, text)

    def write_image(self, image) -> None:
        image = image.convertToFormat(image.Format.Format_RGBA8888)
        width, height = image.width(), image.height()
        raw_bytes = bytes(image.bits())
        self._executor.submit(self._write_image_bg, raw_bytes, width, height)

    def write_files(self, paths: list[str]) -> None:
        self._executor.submit(self._write_files_bg, paths)

    def is_accessible_async(self, callback: Callable[[bool], None]) -> None:
        self._health_executor.submit(self._check_accessible_bg, callback)

    # ------------------------------------------------------------------
    # Background (worker thread) implementations
    # ------------------------------------------------------------------

    def _write_text_bg(self, text: str) -> None:
        if not self._wait_for_accessible():
            return
        data = text.encode("utf-8")
        _log().log(f"FolderWriter: writing text ({len(data)} bytes)")
        if self._write_atomic("klip.txt", data):
            self._write_meta("klip.txt", content_type="text", mime="text/plain")

    def _write_image_bg(self, raw_bytes: bytes, width: int, height: int) -> None:
        if not self._wait_for_accessible():
            return
        buf = BytesIO()
        from PIL import Image as PilImage
        pil = PilImage.frombytes("RGBA", (width, height), raw_bytes)
        pil.save(buf, format="PNG")
        data = buf.getvalue()
        _log().log(f"FolderWriter: writing image ({width}x{height}, {len(data)} bytes)")
        if self._write_atomic("klip.png", data):
            self._write_meta("klip.png", content_type="image", mime="image/png")

    def _write_files_bg(self, paths: list[str]) -> None:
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
            self._subprocess_copy(src, dest_tmp, timeout=_COPY_TIMEOUT_S)
            self._subprocess_move(dest_tmp, dest_final, timeout=_MOVE_TIMEOUT_S)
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
        self._mark_success("file")

    def _check_accessible_bg(self, callback: Callable[[bool], None]) -> None:
        result = self._is_accessible()
        callback(result)

    # ------------------------------------------------------------------
    # Subprocess-based I/O helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _subprocess_copy(src: Path, dest: Path, timeout: float = _COPY_TIMEOUT_S) -> None:
        try:
            subprocess.run(
                ["cp", str(src), str(dest)],
                timeout=timeout, capture_output=True, check=True,
            )
        except subprocess.TimeoutExpired:
            raise OSError(f"cp timed out after {timeout}s: {src} -> {dest}")
        except subprocess.CalledProcessError as exc:
            raise OSError(f"cp failed (exit {exc.returncode}): {src} -> {dest}")

    @staticmethod
    def _subprocess_move(src: Path, dest: Path, timeout: float = _MOVE_TIMEOUT_S) -> None:
        try:
            subprocess.run(
                ["mv", str(src), str(dest)],
                timeout=timeout, capture_output=True, check=True,
            )
        except subprocess.TimeoutExpired:
            raise OSError(f"mv timed out after {timeout}s: {src} -> {dest}")
        except subprocess.CalledProcessError as exc:
            raise OSError(f"mv failed (exit {exc.returncode}): {src} -> {dest}")

    @staticmethod
    def _subprocess_write(path: Path, data: bytes, timeout: float = _COPY_TIMEOUT_S) -> None:
        try:
            subprocess.run(
                ["dd", f"of={str(path)}", "status=none"],
                input=data,
                timeout=timeout, capture_output=True, check=True,
            )
        except subprocess.TimeoutExpired:
            raise OSError(f"dd timed out after {timeout}s: {path}")
        except subprocess.CalledProcessError as exc:
            raise OSError(f"dd failed (exit {exc.returncode}): {path}")

    # ------------------------------------------------------------------
    # Atomic write with subprocess I/O
    # ------------------------------------------------------------------

    def _write_atomic(self, filename: str, data: bytes) -> bool:
        tmp = self._folder / (filename + ".tmp")
        final = self._folder / filename
        with tempfile.NamedTemporaryFile(delete=False) as f:
            local_tmp = Path(f.name)
        try:
            local_tmp.write_bytes(data)
            self._subprocess_copy(local_tmp, tmp)
            self._subprocess_move(tmp, final)
        except OSError as exc:
            _log().log(f"FolderWriter: write failed — {exc}")
            self._notify_error(exc)
            return False
        finally:
            local_tmp.unlink(missing_ok=True)
        self._mark_success(filename.split(".")[0])
        return True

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
        raw = json.dumps(meta, indent=2).encode("utf-8")
        with tempfile.NamedTemporaryFile(delete=False) as f:
            local_tmp = Path(f.name)
        try:
            local_tmp.write_bytes(raw)
            self._subprocess_copy(local_tmp, meta_tmp, timeout=_COPY_TIMEOUT_S)
            self._subprocess_move(meta_tmp, meta_final, timeout=_MOVE_TIMEOUT_S)
        except OSError as exc:
            _log().log(f"FolderWriter: meta write failed — {exc}")
            self._notify_error(exc)
        finally:
            local_tmp.unlink(missing_ok=True)

    def _mark_success(self, content_type: str) -> None:
        self._last_successful_ts = time.monotonic()
        self.write_succeeded.emit(content_type)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _wait_for_accessible(self, retry_delay: float = 2.0) -> bool:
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
        if self._folder is None:
            return False
        try:
            subprocess.run(
                ["test", "-w", str(self._folder)],
                timeout=_ACCESS_TIMEOUT_S, capture_output=True, check=True,
            )
            return True
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError):
            return False

    def is_accessible(self) -> bool:
        return self._is_accessible()

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False)
        self._health_executor.shutdown(wait=False)

    def _notify_error(self, exc: Exception) -> None:
        self.error.emit(exc)
