"""Klipshare entry point — detects platform and launches the appropriate app."""

from __future__ import annotations

import sys

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("Klipshare")
    app.setOrganizationName("klipshare")
    app.setQuitOnLastWindowClosed(False)
    app._restart_requested = False

    if sys.platform.startswith("linux"):
        from app_linux import LinuxApp
        klipshare = LinuxApp(app)
    elif sys.platform == "darwin":
        from app_mac import MacApp
        klipshare = MacApp(app)
    else:
        print(f"Unsupported platform: {sys.platform}", file=sys.stderr)
        sys.exit(1)

    exit_code = app.exec()
    klipshare.shutdown()

    if getattr(app, "_restart_requested", False):
        QProcess.startDetached(sys.executable, sys.argv)

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
