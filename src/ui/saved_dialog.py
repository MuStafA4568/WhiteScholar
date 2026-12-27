"""Диалог избранных статей / списка литературы с экспортом (ГОСТ, BibTeX, RIS, CSV)."""
from __future__ import annotations

import csv

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from PyQt6.QtCore import Qt

from ..citations import CITATION_STYLES, format_bibtex, format_citation, format_ris
from ..db import Database
from ..models import Article


class SavedDialog(QDialog):
    bookmarks_changed = pyqtSignal()

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Список литературы (избранное) — WhiteScholar")
        self.resize(940, 620)
        self._items: list[tuple[Article, str, str, str]] = []
        self._build()
        self._reload()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        self.count_lbl = QLabel("Сохранено статей: 0")
        self.count_lbl.setStyleSheet("font-size: 14px; font-weight: 600;")
        top.addWidget(self.count_lbl)
        top.addStretch()

        top.addWidget(QLabel("Формат списка:"))
        self.style_cb = QComboBox()
        for sid, label, _ in CITATION_STYLES:
            self.style_cb.addItem(label, sid)
        self.style_cb.currentIndexChanged.connect(self._update_preview)
        top.addWidget(self.style_cb)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Название", "Авторы", "Журнал", "Год", "БС РЦНИ"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        splitter.addWidget(self.table)

        prev_box = QWidget()
        pl = QVBoxLayout(prev_box)
        pl.setContentsMargins(0, 6, 0, 0)
        pl.addWidget(QLabel("Предпросмотр готового списка литературы:"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        mono = QFont("Segoe UI", 10)
        self.preview.setFont(mono)
        pl.addWidget(self.preview)
        splitter.addWidget(prev_box)
        splitter.setSizes([300, 220])
        layout.addWidget(splitter, 1)

        btm = QHBoxLayout()
        del_btn = QPushButton("Удалить выбранную")
        del_btn.clicked.connect(self._remove_selected)
        btm.addWidget(del_btn)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #137333; font-weight: 600;")
        btm.addWidget(self.status_lbl)
        btm.addStretch()

        copy_btn = QPushButton("Копировать весь список")
        copy_btn.clicked.connect(self._copy_all)
        btm.addWidget(copy_btn)

        exp_bib_btn = QPushButton("Экспорт .BIB")
        exp_bib_btn.clicked.connect(self._export_bib)
        btm.addWidget(exp_bib_btn)

        exp_ris_btn = QPushButton("Экспорт .RIS")
        exp_ris_btn.clicked.connect(self._export_ris)
        btm.addWidget(exp_ris_btn)

        exp_txt_btn = QPushButton("Экспорт .TXT / .CSV…")
        exp_txt_btn.setObjectName("primaryBtnSmall")
        exp_txt_btn.clicked.connect(self._export_txt_csv)
        btm.addWidget(exp_txt_btn)

        layout.addLayout(btm)

    def _reload(self) -> None:
        self._items = self.db.list_bookmarks()
        self.count_lbl.setText(f"Сохранено статей: {len(self._items)}")
        self.table.setRowCount(len(self._items))
        for r, (art, _folder, _note, _dt) in enumerate(self._items):
            self.table.setItem(r, 0, QTableWidgetItem(art.title))
            auths = ", ".join(art.authors[:2]) + (" и др." if len(art.authors) > 2 else "")
            self.table.setItem(r, 1, QTableWidgetItem(auths))
            self.table.setItem(r, 2, QTableWidgetItem(art.journal))
            self.table.setItem(r, 3, QTableWidgetItem(str(art.year or "")))
            lvl = f"Ур. {art.whitelist_level}" if art.whitelist_level in (1, 2, 3, 4) else "—"
            li = QTableWidgetItem(lvl)
            li.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(r, 4, li)
        self._update_preview()

    def _build_bibliography_text(self) -> str:
        sid = self.style_cb.currentData()
        if not self._items:
            return ""
        if sid == "bibtex":
            return "\n\n".join(format_bibtex(a) for a, *_ in self._items)
        lines = []
        for idx, (art, *_rest) in enumerate(self._items, start=1):
            lines.append(f"{idx}. {format_citation(art, sid)}")
        return "\n".join(lines)

    def _update_preview(self) -> None:
        self.preview.setPlainText(self._build_bibliography_text())

    def _remove_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._items):
            art = self._items[row][0]
            self.db.remove_bookmark(art.uid)
            self._reload()
            self.bookmarks_changed.emit()

    def _copy_all(self) -> None:
        text = self._build_bibliography_text()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.status_lbl.setText("✓ Список скопирован!")
        QTimer.singleShot(2500, lambda: self.status_lbl.setText(""))

    def _export_bib(self) -> None:
        if not self._items:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт BibTeX", "bibliography.bib", "BibTeX (*.bib)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n\n".join(format_bibtex(a) for a, *_ in self._items) + "\n")
            self.status_lbl.setText("✓ Экспорт .BIB готов!")

    def _export_ris(self) -> None:
        if not self._items:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт RIS", "bibliography.ris", "RIS (*.ris)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n\n".join(format_ris(a) for a, *_ in self._items) + "\n")
            self.status_lbl.setText("✓ Экспорт .RIS готов!")

    def _export_txt_csv(self) -> None:
        if not self._items:
            return
        path, sel = QFileDialog.getSaveFileName(
            self, "Экспорт списка литературы", "bibliography.txt", "Text (*.txt);;CSV (Excel) (*.csv)"
        )
        if not path:
            return
        if path.lower().endswith(".csv") or "CSV" in sel:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["Название", "Авторы", "Журнал", "Год", "ISSN", "DOI", "Уровень БС РЦНИ", "Цитирований", "URL"])
                for a, *_ in self._items:
                    w.writerow([
                        a.title,
                        ", ".join(a.authors),
                        a.journal,
                        a.year or "",
                        a.issns[0] if a.issns else "",
                        a.clean_doi,
                        a.whitelist_level if a.whitelist_level else "",
                        a.cited_by_count,
                        a.doi_url or a.url or a.pdf_url,
                    ])
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self._build_bibliography_text() + "\n")
        self.status_lbl.setText("✓ Файл сохранён!")
        QMessageBox.information(self, "Экспорт", f"Список литературы сохранён:\n{path}")
