"""Application-wide log bus: thread-safe signal-based logger."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QObject, Signal


class LogBus(QObject):
    """Singleton QObject that broadcasts log messages as Qt signals.

    Safe to call from any thread — Qt automatically queues cross-thread
    signal emissions to the receiver's thread.
    """

    message = Signal(str)

    _instance: "LogBus | None" = None

    @classmethod
    def instance(cls) -> "LogBus":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.message.emit(f"[{ts}] {msg}")
