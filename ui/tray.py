"""Shared system tray icon for both Linux and macOS."""

from __future__ import annotations

from PySide6.QtCore import QObject
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def _make_icon(active: bool) -> QIcon:
    px = QPixmap(22, 22)
    px.fill(QColor("transparent"))
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor("#22c55e") if active else QColor("#6b7280")
    painter.setBrush(color)
    painter.setPen(color)
    painter.drawEllipse(3, 3, 16, 16)
    painter.end()
    return QIcon(px)


class KlipTray(QObject):
    """System tray icon with Settings and Quit actions."""

    def __init__(self, app, on_settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app = app
        self._tray = QSystemTrayIcon(self)
        self._tray.setIcon(_make_icon(False))
        self._tray.setToolTip("Klipshare")

        menu = QMenu()
        settings_action = menu.addAction("Settings…")
        settings_action.triggered.connect(on_settings)
        menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self._app.quit)

        self._tray.setContextMenu(menu)
        self._tray.show()

    def set_active(self, active: bool, tooltip: str = "") -> None:
        self._tray.setIcon(_make_icon(active))
        if tooltip:
            self._tray.setToolTip(tooltip)

    def notify(self, title: str, message: str) -> None:
        self._tray.showMessage(
            title, message, QSystemTrayIcon.MessageIcon.Information, 2000
        )
