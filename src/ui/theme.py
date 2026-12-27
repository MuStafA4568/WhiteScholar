"""Светлая (в стиле Google Scholar) и тёмная темы оформления QSS."""
from __future__ import annotations

from PyQt6.QtGui import QColor, QPalette

LIGHT_PALETTE = {
    "bg": "#F4F6FA",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFD",
    "border": "#DFE3EB",
    "border_strong": "#C4CBD8",
    "text": "#1F2937",
    "text_muted": "#5F6B7A",
    "title": "#1A0DAB",
    "title_hover": "#1558B0",
    "meta_green": "#0D652D",
    "accent": "#1A73E8",
    "accent_hover": "#1557B0",
    "accent_soft": "#E8F0FE",
    "danger": "#B3261E",
    "warn_bg": "#FEF7E0",
    "warn_fg": "#8D5A00",
    "warn_border": "#F2D17B",
}

DARK_PALETTE = {
    "bg": "#11151C",
    "surface": "#191F29",
    "surface_alt": "#1F2734",
    "border": "#2B3444",
    "border_strong": "#3B475C",
    "text": "#E6ECF5",
    "text_muted": "#9AA7BA",
    "title": "#8AB4F8",
    "title_hover": "#AECBFA",
    "meta_green": "#81C995",
    "accent": "#4F8EF7",
    "accent_hover": "#6EA3F9",
    "accent_soft": "#1E3252",
    "danger": "#F28B82",
    "warn_bg": "#332914",
    "warn_fg": "#FDD663",
    "warn_border": "#5C4718",
}


def level_badge_style(level: int, dark: bool = False) -> tuple[str, str, str]:
    """Возвращает (bg, fg, border) для бейджа уровня Белого списка РЦНИ."""
    if level == 1:
        return ("#123C28", "#81E6A8", "#1F6B46") if dark else ("#E6F4EA", "#137333", "#A8DAB5")
    if level == 2:
        return ("#173252", "#8AB4F8", "#2B568A") if dark else ("#E8F0FE", "#1967D2", "#AECBFA")
    if level == 3:
        return ("#3A2D12", "#FDD663", "#6B521D") if dark else ("#FEF7E0", "#9A6700", "#F6D57A")
    if level == 4:
        return ("#2C2240", "#C8B6FF", "#4E3D73") if dark else ("#F3EFFE", "#5E35B1", "#D7C9FA")
    return ("#242B36", "#9AA7BA", "#364152") if dark else ("#F1F3F6", "#5F6B7A", "#D8DEE6")


def build_palette(dark: bool = False) -> QPalette:
    """Формирует QPalette, чтобы выпадающие списки не перехватывали тёмную тему Windows."""
    p = DARK_PALETTE if dark else LIGHT_PALETTE
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(p["bg"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(p["text"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(p["surface"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(p["surface_alt"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(p["text"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(p["surface"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(p["text"]))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(p["surface"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(p["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(p["accent_soft"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(p["text"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(p["text_muted"]))
    return pal


def build_stylesheet(dark: bool = False) -> str:
    p = DARK_PALETTE if dark else LIGHT_PALETTE
    return f"""
    QWidget {{
        background-color: {p['bg']};
        color: {p['text']};
        font-family: "Segoe UI", "Inter", Arial, sans-serif;
        font-size: 13px;
    }}
    QMainWindow, QDialog {{
        background-color: {p['bg']};
    }}
    QFrame#headerBar {{
        background-color: {p['surface']};
        border-bottom: 1px solid {p['border']};
    }}
    QFrame#sidebar {{
        background-color: {p['surface']};
        border-right: 1px solid {p['border']};
    }}
    QFrame#articleCard {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}
    QFrame#articleCard:hover {{
        border: 1px solid {p['border_strong']};
    }}
    QFrame#statBar {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 8px;
    }}
    QFrame#warnBanner {{
        background-color: {p['warn_bg']};
        border: 1px solid {p['warn_border']};
        border-radius: 8px;
    }}
    QFrame#warnBanner QLabel {{
        background: transparent;
        color: {p['warn_fg']};
    }}
    QFrame#abstractBox {{
        background-color: {p['surface_alt']};
        border-left: 3px solid {p['accent']};
        border-radius: 4px;
    }}
    QFrame#abstractBox QLabel {{
        background: transparent;
    }}
    QLabel {{
        background: transparent;
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
        background-color: {p['surface']};
        color: {p['text']};
        border: 1px solid {p['border_strong']};
        border-radius: 7px;
        padding: 5px 10px;
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{
        border: 1.5px solid {p['accent']};
    }}
    QLineEdit#searchInput {{
        font-size: 14px;
        padding: 9px 16px;
        border-radius: 22px;
        border: 1.5px solid {p['border_strong']};
        background-color: {p['surface']};
    }}
    QLineEdit#searchInput:focus {{
        border: 2px solid {p['accent']};
    }}
    QPushButton {{
        background-color: {p['surface']};
        color: {p['text']};
        border: 1px solid {p['border_strong']};
        border-radius: 7px;
        padding: 6px 12px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {p['surface_alt']};
        border-color: {p['accent']};
    }}
    QPushButton:pressed {{
        background-color: {p['accent_soft']};
    }}
    QPushButton:disabled {{
        color: {p['text_muted']};
        border-color: {p['border']};
    }}
    QPushButton#primaryBtn {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 20px;
        padding: 9px 22px;
        font-weight: 600;
        font-size: 13.5px;
    }}
    QPushButton#primaryBtn:hover {{
        background-color: {p['accent_hover']};
    }}
    QPushButton#primaryBtnSmall {{
        background-color: {p['accent']};
        color: #FFFFFF;
        border: none;
        border-radius: 7px;
        padding: 6px 14px;
        font-weight: 600;
    }}
    QPushButton#primaryBtnSmall:hover {{
        background-color: {p['accent_hover']};
    }}
    QPushButton#chipBtn {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 14px;
        padding: 5px 12px;
        font-size: 12.5px;
    }}
    QPushButton#chipBtn:hover {{
        background-color: {p['accent_soft']};
        border-color: {p['accent']};
        color: {p['accent']};
    }}
    QPushButton#cardAction {{
        background-color: transparent;
        color: {p['text_muted']};
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 4px 8px;
        font-size: 12.5px;
        font-weight: 500;
    }}
    QPushButton#cardAction:hover {{
        background-color: {p['accent_soft']};
        color: {p['accent']};
        border-color: {p['border']};
    }}
    QPushButton#cardActionActive {{
        background-color: {p['accent_soft']};
        color: {p['accent']};
        border: 1px solid {p['accent']};
        border-radius: 6px;
        padding: 4px 8px;
        font-size: 12.5px;
        font-weight: 600;
    }}
    QPushButton#pdfBtn {{
        background-color: {"#123C28" if dark else "#E6F4EA"};
        color: {"#81E6A8" if dark else "#137333"};
        border: 1px solid {"#1F6B46" if dark else "#A8DAB5"};
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#pdfBtn:hover {{
        background-color: {"#1A5236" if dark else "#CEEAD6"};
    }}
    QPushButton#yearPill {{
        background-color: {p['surface_alt']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        padding: 3px 8px;
        font-size: 12px;
    }}
    QPushButton#yearPill:checked {{
        background-color: {p['accent_soft']};
        border-color: {p['accent']};
        color: {p['accent']};
        font-weight: 600;
    }}
    QCheckBox {{
        background: transparent;
        spacing: 7px;
        padding: 2px 0;
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1.5px solid {p['border_strong']};
        background-color: {p['surface']};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p['accent']};
        border-color: {p['accent']};
    }}
    QScrollArea {{
        border: none;
        background-color: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p['border_strong']};
        border-radius: 5px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p['text_muted']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['border']};
        border-radius: 8px;
        background-color: {p['surface']};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: {p['surface_alt']};
        color: {p['text_muted']};
        border: 1px solid {p['border']};
        border-bottom: none;
        padding: 7px 14px;
        margin-right: 3px;
        border-top-left-radius: 7px;
        border-top-right-radius: 7px;
        font-weight: 500;
    }}
    QTabBar::tab:selected {{
        background-color: {p['surface']};
        color: {p['accent']};
        font-weight: 600;
    }}
    QTableWidget {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        gridline-color: {p['border']};
        selection-background-color: {p['accent_soft']};
        selection-color: {p['text']};
    }}
    QHeaderView::section {{
        background-color: {p['surface_alt']};
        color: {p['text_muted']};
        border: none;
        border-bottom: 1px solid {p['border']};
        border-right: 1px solid {p['border']};
        padding: 6px 8px;
        font-weight: 600;
    }}
    QComboBox QAbstractItemView, QComboBox QListView, QListView {{
        background-color: {p['surface']};
        color: {p['text']};
        border: 1px solid {p['border_strong']};
        border-radius: 6px;
        padding: 3px;
        outline: 0px;
        selection-background-color: {p['accent_soft']};
        selection-color: {p['text']};
    }}
    QComboBox QAbstractItemView::item, QComboBox QListView::item {{
        background-color: {p['surface']};
        color: {p['text']};
        padding: 6px 10px;
        min-height: 22px;
        border-radius: 4px;
    }}
    QComboBox QAbstractItemView::item:hover, QComboBox QListView::item:hover {{
        background-color: {p['surface_alt']};
        color: {p['text']};
    }}
    QComboBox QAbstractItemView::item:selected, QComboBox QListView::item:selected {{
        background-color: {p['accent_soft']};
        color: {p['text']};
    }}
    QToolTip {{
        background-color: {p['surface']};
        color: {p['text']};
        border: 1px solid {p['border_strong']};
        padding: 4px 8px;
        border-radius: 5px;
    }}
    """
