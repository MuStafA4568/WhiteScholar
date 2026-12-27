"""Менеджер Белого списка РЦНИ: просмотр, поиск, импорт CSV/JSON/XLSX, онлайн-проверка ISSN."""
from __future__ import annotations

import webbrowser

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..db import Database, extract_issns, normalize_issn
from ..models import JournalInfo
from ..sources.rcsi_sync import fetch_rcsi_level

RCSI_URL = "https://journalrank.rcsi.science/ru/record-sources/"


class _RcsiCheckWorker(QThread):
    finished_ok = pyqtSignal(dict)
    finished_none = pyqtSignal(str)
    finished_err = pyqtSignal(str)

    def __init__(self, issn: str) -> None:
        super().__init__()
        self.issn = issn

    def run(self) -> None:
        try:
            res = fetch_rcsi_level(self.issn, timeout=8)
            if res is None:
                self.finished_none.emit(self.issn)
            else:
                self.finished_ok.emit(res)
        except Exception as exc:
            self.finished_err.emit(str(exc))


class _AddJournalDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, existing: JournalInfo | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Добавить / изменить журнал")
        self.resize(460, 340)
        self.result_info: JournalInfo | None = None
        self._existing = existing

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.title_ed = QLineEdit(existing.title if existing else "")
        self.issn_ed = QLineEdit(", ".join(existing.issns) if existing else "")
        self.issn_ed.setPlaceholderText("Например: 0042-8736, 1999-8619")
        self.level_sp = QSpinBox()
        self.level_sp.setRange(0, 4)
        self.level_sp.setValue(existing.level if existing else 1)
        self.level_sp.setSpecialValueText("Не в списке (0)")
        self.country_ed = QLineEdit(existing.country if existing else "RU")
        self.pub_ed = QLineEdit(existing.publisher if existing else "")
        self.notes_ed = QLineEdit(existing.notes if existing else "")

        flags_row = QHBoxLayout()
        self.rsci_cb = QCheckBox("RSCI")
        self.vak_cb = QCheckBox("ВАК")
        self.scopus_cb = QCheckBox("Scopus")
        self.wos_cb = QCheckBox("WoS")
        if existing:
            self.rsci_cb.setChecked(existing.rsci)
            self.vak_cb.setChecked(existing.vak)
            self.scopus_cb.setChecked(existing.scopus)
            self.wos_cb.setChecked(existing.wos)
        for cb in (self.rsci_cb, self.vak_cb, self.scopus_cb, self.wos_cb):
            flags_row.addWidget(cb)

        form.addRow("Название *:", self.title_ed)
        form.addRow("ISSN (через запятую) *:", self.issn_ed)
        form.addRow("Уровень БС РЦНИ:", self.level_sp)
        form.addRow("Страна (код):", self.country_ed)
        form.addRow("Издательство:", self.pub_ed)
        form.addRow("Индексация:", flags_row)
        form.addRow("Примечание:", self.notes_ed)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_save(self) -> None:
        title = self.title_ed.text().strip()
        issns = extract_issns(self.issn_ed.text())
        if not title or not issns:
            QMessageBox.warning(self, "Проверка", "Укажите название журнала и хотя бы один корректный ISSN (XXXX-XXXX).")
            return
        self.result_info = JournalInfo(
            id=self._existing.id if self._existing else None,
            title=title,
            issn_l=issns[0],
            issns=issns,
            level=self.level_sp.value(),
            state="active",
            country=self.country_ed.text().strip().upper(),
            publisher=self.pub_ed.text().strip(),
            rsci=self.rsci_cb.isChecked(),
            vak=self.vak_cb.isChecked(),
            scopus=self.scopus_cb.isChecked(),
            wos=self.wos_cb.isChecked(),
            source="manual",
            notes=self.notes_ed.text().strip(),
        )
        self.accept()


class WhitelistDialog(QDialog):
    whitelist_changed = pyqtSignal()

    def __init__(self, db: Database, initial_query: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Белый список РЦНИ — управление базой журналов")
        self.resize(940, 620)
        self._worker: _RcsiCheckWorker | None = None
        self._journals: list[JournalInfo] = []
        self._build(initial_query)
        self._refresh_stats()
        self._load_table()

    def _build(self, initial_query: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Info banner
        banner = QFrame()
        banner.setObjectName("statBar")
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        self.stats_lbl = QLabel()
        self.stats_lbl.setWordWrap(True)
        bl.addWidget(self.stats_lbl, 1)

        dl_btn = QPushButton("Открыть сайт РЦНИ ↗")
        dl_btn.clicked.connect(lambda: webbrowser.open(RCSI_URL))
        bl.addWidget(dl_btn)

        imp_btn = QPushButton("Импорт CSV / JSON / XLSX…")
        imp_btn.setObjectName("primaryBtnSmall")
        imp_btn.setToolTip("Загрузите выгрузку Белого списка с journalrank.rcsi.science или свой Excel-файл")
        imp_btn.clicked.connect(self._import_file)
        bl.addWidget(imp_btn)
        layout.addWidget(banner)

        note = QLabel(
            "💡 По умолчанию загружен стартовый справочник ведущих российских и международных журналов "
            "(ISSN проверены через OpenAlex). Для полного официального перечня (~30 000 журналов) скачайте "
            "CSV или JSON на journalrank.rcsi.science и нажмите «Импорт»."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #5F6B7A; font-size: 12px;")
        layout.addWidget(note)

        # Filter + Online Check row
        ctrl = QHBoxLayout()
        self.search_ed = QLineEdit(initial_query)
        self.search_ed.setPlaceholderText("Поиск по названию, издательству или ISSN (например: 0042-8736)…")
        self.search_ed.textChanged.connect(self._load_table)
        ctrl.addWidget(self.search_ed, 2)

        self.lvl_cb = QComboBox()
        self.lvl_cb.addItem("Все уровни", None)
        for lv in (1, 2, 3, 4):
            self.lvl_cb.addItem(f"Уровень {lv}", lv)
        self.lvl_cb.currentIndexChanged.connect(self._load_table)
        ctrl.addWidget(self.lvl_cb)

        self.country_cb = QComboBox()
        self.country_cb.addItem("Все страны", "")
        self.country_cb.addItem("Россия (RU)", "RU")
        self.country_cb.currentIndexChanged.connect(self._load_table)
        ctrl.addWidget(self.country_cb)

        self.check_btn = QPushButton("Проверить ISSN в РЦНИ")
        self.check_btn.setToolTip("Онлайн-запрос к journalrank.rcsi.science/api/record-sources/{issn}/level")
        self.check_btn.clicked.connect(self._check_online)
        ctrl.addWidget(self.check_btn)
        layout.addLayout(ctrl)

        # Table
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Название журнала", "ISSN", "Уровень БС", "Страна", "Индексация", "Источник"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.doubleClicked.connect(self._edit_selected)
        layout.addWidget(self.table, 1)

        # Bottom actions
        btm = QHBoxLayout()
        add_btn = QPushButton("+ Добавить журнал")
        add_btn.clicked.connect(self._add_journal)
        btm.addWidget(add_btn)

        edit_btn = QPushButton("Изменить")
        edit_btn.clicked.connect(self._edit_selected)
        btm.addWidget(edit_btn)

        del_btn = QPushButton("Удалить")
        del_btn.clicked.connect(self._delete_selected)
        btm.addWidget(del_btn)

        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #5F6B7A; font-size: 12px;")
        btm.addWidget(self.status_lbl, 1)

        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(self.accept)
        btm.addWidget(close_btn)
        layout.addLayout(btm)

    def _refresh_stats(self) -> None:
        st = self.db.get_whitelist_stats()
        bl = st["by_level"]
        self.stats_lbl.setText(
            f"<b>Всего журналов: {st['total']}</b> (РФ: {st['ru']}, зарубежных: {st['intl']}, "
            f"ISSN: {st['issns']})  ·  "
            f"Ур.1: {bl.get(1, 0)}  |  Ур.2: {bl.get(2, 0)}  |  Ур.3: {bl.get(3, 0)}  |  Ур.4: {bl.get(4, 0)}"
        )

    def _load_table(self) -> None:
        q = self.search_ed.text().strip()
        lv = self.lvl_cb.currentData()
        country = self.country_cb.currentData() or ""
        self._journals = self.db.list_journals(query=q, level=lv, country=country, limit=500)
        self.table.setRowCount(len(self._journals))

        src_names = {
            "seed_openalex": "Справочник*",
            "rcsi_import": "Импорт РЦНИ",
            "rcsi_api": "API РЦНИ",
            "manual": "Вручную",
        }
        for row, j in enumerate(self._journals):
            self.table.setItem(row, 0, QTableWidgetItem(j.title))
            self.table.setItem(row, 1, QTableWidgetItem(", ".join(j.issns[:2])))
            lvl_item = QTableWidgetItem(j.level_label)
            lvl_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 2, lvl_item)
            c_item = QTableWidgetItem(j.country)
            c_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 3, c_item)
            self.table.setItem(row, 4, QTableWidgetItem(", ".join(j.badges_text)))
            self.table.setItem(row, 5, QTableWidgetItem(src_names.get(j.source, j.source)))

        self.status_lbl.setText(f"Показано записей: {len(self._journals)} (лимит просмотра 500)")

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Импорт Белого списка РЦНИ",
            "",
            "Таблицы и JSON (*.csv *.json *.xlsx *.tsv);;Все файлы (*.*)",
        )
        if not path:
            return
        try:
            count = self.db.import_file(path)
            self._refresh_stats()
            self._load_table()
            self.whitelist_changed.emit()
            QMessageBox.information(
                self,
                "Импорт завершён",
                f"Успешно импортировано / обновлено журналов: {count}.",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка импорта", f"Не удалось загрузить файл:\n{exc}")

    def _selected_journal(self) -> JournalInfo | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._journals):
            return self._journals[row]
        return None

    def _add_journal(self) -> None:
        dlg = _AddJournalDialog(self)
        if dlg.exec() and dlg.result_info:
            self.db.upsert_journal(dlg.result_info)
            self._refresh_stats()
            self._load_table()
            self.whitelist_changed.emit()

    def _edit_selected(self) -> None:
        j = self._selected_journal()
        if not j:
            return
        dlg = _AddJournalDialog(self, existing=j)
        if dlg.exec() and dlg.result_info:
            self.db.upsert_journal(dlg.result_info)
            self._refresh_stats()
            self._load_table()
            self.whitelist_changed.emit()

    def _delete_selected(self) -> None:
        j = self._selected_journal()
        if not j or j.id is None:
            return
        ans = QMessageBox.question(self, "Удаление", f"Удалить журнал «{j.title}» из локальной базы?")
        if ans == QMessageBox.StandardButton.Yes:
            self.db.delete_journal(j.id)
            self._refresh_stats()
            self._load_table()
            self.whitelist_changed.emit()

    def _check_online(self) -> None:
        issn = normalize_issn(self.search_ed.text())
        if not issn:
            j = self._selected_journal()
            if j and j.issns:
                issn = j.issns[0]
        if not issn:
            QMessageBox.information(
                self,
                "Проверка ISSN",
                "Введите ISSN (например, 0042-8736) в строку поиска или выберите журнал в таблице.",
            )
            return
        self.check_btn.setEnabled(False)
        self.status_lbl.setText(f"Запрос к API РЦНИ для {issn}…")
        self._worker = _RcsiCheckWorker(issn)
        self._worker.finished_ok.connect(self._on_rcsi_ok)
        self._worker.finished_none.connect(self._on_rcsi_none)
        self._worker.finished_err.connect(self._on_rcsi_err)
        self._worker.start()

    def _on_rcsi_ok(self, res: dict) -> None:
        self.check_btn.setEnabled(True)
        issn = res["issn"]
        lvl = res["level"]
        existing = self.db.lookup_journal([issn])
        if existing and lvl in (1, 2, 3, 4):
            existing.level = lvl
            existing.source = "rcsi_api"
            existing.state = "active"
            self.db.upsert_journal(existing)
            self._refresh_stats()
            self._load_table()
            self.whitelist_changed.emit()
        self.status_lbl.setText(f"API РЦНИ: {issn} → Уровень {lvl}" if lvl else f"API РЦНИ: {issn} (получен ответ)")
        QMessageBox.information(
            self,
            "Результат проверки РЦНИ",
            f"ISSN: {issn}\nУровень в Белом списке: {lvl if lvl else 'см. ответ API'}\n\nДанные локальной базы обновлены.",
        )

    def _on_rcsi_none(self, issn: str) -> None:
        self.check_btn.setEnabled(True)
        self.status_lbl.setText(f"API РЦНИ: {issn} не найден")
        QMessageBox.information(self, "Результат проверки РЦНИ", f"Журнал с ISSN {issn} не найден в Белом списке РЦНИ.")

    def _on_rcsi_err(self, msg: str) -> None:
        self.check_btn.setEnabled(True)
        self.status_lbl.setText("Сервер РЦНИ недоступен")
        QMessageBox.warning(
            self,
            "Нет связи с API РЦНИ",
            f"Не удалось подключиться к journalrank.rcsi.science:\n{msg}\n\n"
            "Вы можете скачать CSV/JSON вручную на сайте и загрузить через кнопку «Импорт».",
        )
