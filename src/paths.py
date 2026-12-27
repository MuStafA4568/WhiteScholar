"""Разрешение путей для обычного запуска Python и собранного PyInstaller EXE."""
from __future__ import annotations

import os
import sys


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_base_dir() -> str:
    """Папка ресурсов только для чтения (внутри _MEIPASS для EXE или корень проекта)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return str(sys._MEIPASS)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(*parts: str) -> str:
    return os.path.join(app_base_dir(), *parts)


def user_data_dir() -> str:
    """
    Папка для пользовательской БД (whitescholar.db):
    - В режиме разработки: <проект>/data
    - В собранном Windows EXE: %APPDATA%/WhiteScholar
    - В собранном macOS APP: ~/Library/Application Support/WhiteScholar
    - Резервный вариант: <папка с исполняемым файлом>/data
    """
    if not is_frozen():
        d = os.path.join(app_base_dir(), "data")
        os.makedirs(d, exist_ok=True)
        return d

    if sys.platform == "darwin":
        d = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "WhiteScholar")
        try:
            os.makedirs(d, exist_ok=True)
            return d
        except OSError:
            pass
    else:
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
        if appdata:
            d = os.path.join(appdata, "WhiteScholar")
            try:
                os.makedirs(d, exist_ok=True)
                return d
            except OSError:
                pass

    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    d = os.path.join(exe_dir, "data")
    os.makedirs(d, exist_ok=True)
    return d
