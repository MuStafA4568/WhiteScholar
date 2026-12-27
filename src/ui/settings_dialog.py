"""Диалог настроек WhiteScholar (API-ключи, email для Crossref, кэш)."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..db import Database


class SettingsDialog(QDialog):
    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Настройки — WhiteScholar")
        self.resize(520, 260)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        form = QFormLayout()
        self.email_ed = QLineEdit(db.get_setting("contact_email", ""))
        self.email_ed.setPlaceholderText("you@university.ru (для вежливого пула OpenAlex / Crossref)")
        form.addRow("Email для API:", self.email_ed)

        self.s2_ed = QLineEdit(db.get_setting("s2_api_key", ""))
        self.s2_ed.setPlaceholderText("Опционально — снимает лимит 429 в Semantic Scholar")
        self.s2_ed.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Semantic Scholar API Key:", self.s2_ed)
        layout.addLayout(form)

        info = QLabel(
            "OpenAlex, DOAJ и arXiv работают без ключей. Crossref и Semantic Scholar "
            "подключаются по желанию и при наличии ключей работают без ограничений."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #5F6B7A; font-size: 12px;")
        layout.addWidget(info)

        cache_row = QHBoxLayout()
        clr_btn = QPushButton("Очистить кэш поиска")
        clr_btn.clicked.connect(self._clear_cache)
        cache_row.addWidget(clr_btn)
        cache_row.addStretch()
        layout.addLayout(cache_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _clear_cache(self) -> None:
        with self.db._lock:
            self.db._conn.execute("DELETE FROM search_cache")
            self.db._conn.commit()
        QMessageBox.information(self, "Кэш", "Кэш поисковых запросов очищен.")

    def _save(self) -> None:
        self.db.set_setting("contact_email", self.email_ed.text().strip())
        self.db.set_setting("s2_api_key", self.s2_ed.text().strip())
        self.accept()
