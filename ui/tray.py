"""Shared system tray icon for both Linux and macOS."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def _make_icon(state: str) -> QIcon:
    px = QPixmap(22, 22)
    px.fill(QColor("transparent"))
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = {"active": QColor("#22c55e"), "error": QColor("#ef4444")}.get(
        state, QColor("#6b7280")
    )
    painter.setBrush(color)
    painter.setPen(color)
    painter.drawEllipse(3, 3, 16, 16)
    painter.end()
    return QIcon(px)


class KlipTray(QObject):
    """System tray icon with Settings, Restart, and Quit actions."""

    def __init__(
        self,
        app,
        on_settings: Callable[[], None],
        on_restart: Callable[[], None] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._error = False
        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(_make_icon("idle"))
        self._tray.setToolTip("Klipshare")

        menu = QMenu()
        settings_action = menu.addAction("Settings\u2026")
        settings_action.triggered.connect(on_settings)
        menu.addSeparator()
        if on_restart is not None:
            restart_action = menu.addAction("Restart")
            restart_action.triggered.connect(on_restart)
            menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self._app.quit)

        self._tray.setContextMenu(menu)
        self._tray.show()

    def set_active(self, active: bool, tooltip: str = "") -> None:
        if not self._error:
            self._tray.setIcon(_make_icon("active" if active else "idle"))
        if tooltip:
            self._tray.setToolTip(tooltip)

    def set_error(self, error: bool, tooltip: str = "") -> None:
        self._error = error
        self._tray.setIcon(_make_icon("error" if error else "idle"))
        if tooltip:
            self._tray.setToolTip(tooltip)
        elif error:
            self._tray.setToolTip("Klipshare — folder unavailable")
        else:
            self._tray.setToolTip("Klipshare")

    def notify(self, title: str, message: str) -> None:
        self._tray.showMessage(
            title, message, QSystemTrayIcon.MessageIcon.Information, 2000
        )
