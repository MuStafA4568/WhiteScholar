"""Диалог генерации библиографических ссылок (ГОСТ 2018, ГОСТ 2008, BibTeX, APA 7, IEEE)."""
from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..citations import CITATION_STYLES, format_ris
from ..models import Article


class CitationDialog(QDialog):
    def __init__(self, article: Article, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.article = article
        self.setWindowTitle("Цитировать — WhiteScholar")
        self.resize(680, 420)
        self._editors: dict[str, QPlainTextEdit] = {}
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel(self.article.title)
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 14.5px; font-weight: 600;")
        layout.addWidget(title)

        meta_bits = []
        if self.article.journal:
            meta_bits.append(self.article.journal)
        if self.article.year:
            meta_bits.append(str(self.article.year))
        if self.article.whitelist_level in (1, 2, 3, 4):
            meta_bits.append(f"Белый список РЦНИ: Уровень {self.article.whitelist_level}")
        if self.article.clean_doi:
            meta_bits.append(f"DOI: {self.article.clean_doi}")
        meta = QLabel("  ·  ".join(meta_bits))
        meta.setWordWrap(True)
        meta.setStyleSheet("color: #5F6B7A; font-size: 12px;")
        layout.addWidget(meta)

        self.tabs = QTabWidget()
        mono = QFont("Consolas", 10)
        mono.setStyleHint(QFont.StyleHint.Monospace)

        for style_id, label, fn in CITATION_STYLES:
            ed = QPlainTextEdit()
            ed.setReadOnly(True)
            ed.setPlainText(fn(self.article))
            if style_id == "bibtex":
                ed.setFont(mono)
            else:
                ed.setStyleSheet("font-size: 13.5px; padding: 8px;")
            self._editors[style_id] = ed
            self.tabs.addTab(ed, label)

        # Also RIS tab for Zotero / Mendeley
        ris_ed = QPlainTextEdit()
        ris_ed.setReadOnly(True)
        ris_ed.setFont(mono)
        ris_ed.setPlainText(format_ris(self.article))
        self._editors["ris"] = ris_ed
        self.tabs.addTab(ris_ed, "RIS (Zotero)")

        layout.addWidget(self.tabs, 1)

        hint = QLabel(
            "Текст ссылки можно выделить и отредактировать вручную после вставки. "
            "Даты обращения проставляются автоматически."
        )
        hint.setStyleSheet("color: #5F6B7A; font-size: 11.5px;")
        layout.addWidget(hint)

        btn_row = QHBoxLayout()
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #137333; font-weight: 600;")
        btn_row.addWidget(self.status_lbl)
        btn_row.addStretch()

        export_btn = QPushButton("Сохранить в файл…")
        export_btn.clicked.connect(self._export_current)
        btn_row.addWidget(export_btn)

        copy_btn = QPushButton("Скопировать ссылку")
        copy_btn.setObjectName("primaryBtnSmall")
        copy_btn.clicked.connect(self._copy_current)
        btn_row.addWidget(copy_btn)

        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)

        layout.addLayout(btn_row)

    def _current_text_and_style(self) -> tuple[str, str]:
        idx = self.tabs.currentIndex()
        w = self.tabs.widget(idx)
        text = w.toPlainText() if isinstance(w, QPlainTextEdit) else ""
        label = self.tabs.tabText(idx)
        return text, label

    def _copy_current(self) -> None:
        text, _ = self._current_text_and_style()
        QApplication.clipboard().setText(text)
        self.status_lbl.setText("✓ Скопировано в буфер обмена!")
        QTimer.singleShot(2500, lambda: self.status_lbl.setText(""))

    def _export_current(self) -> None:
        text, label = self._current_text_and_style()
        if "BibTeX" in label:
            ext_filter = "BibTeX (*.bib);;Text (*.txt)"
            default_name = "citation.bib"
        elif "RIS" in label:
            ext_filter = "RIS (*.ris);;Text (*.txt)"
            default_name = "citation.ris"
        else:
            ext_filter = "Text (*.txt)"
            default_name = "citation.txt"
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить ссылку", default_name, ext_filter)
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            self.status_lbl.setText(f"✓ Сохранено: {path}")
