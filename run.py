"""Точка входа десктопного приложения WhiteScholar."""
from __future__ import annotations

import os
import sys

# Гарантируем корректный импорт пакета src при запуске из любой директории
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from src.db import Database
from src.paths import resource_path
from src.ui.main_window import MainWindow


def main() -> int:
    # Отдельный AppUserModelID для отображения собственного логотипа на панели задач Windows
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WhiteScholar.App.1")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("WhiteScholar")
    app.setOrganizationName("WhiteScholar")

    icon_candidates = ("icon.ico", "icon.png") if sys.platform == "win32" else ("icon.png", "icon.icns", "icon.ico")
    for name in icon_candidates:
        icon_path = resource_path("assets", name)
        if os.path.exists(icon_path):
            app.setWindowIcon(QIcon(icon_path))
            break

    db = Database()
    window = MainWindow(db)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
