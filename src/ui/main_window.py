"""Главное окно WhiteScholar в стиле Google Scholar."""
from __future__ import annotations

import datetime as _dt
import os
from typing import Optional

from PyQt6.QtCore import (
    QObject,
    QRunnable,
    QStringListModel,
    Qt,
    QThreadPool,
    pyqtSignal,
)
from PyQt6.QtGui import QCursor, QIcon, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..db import Database
from ..models import Article, SearchFilters, SearchResult
from ..paths import resource_path
from ..search_engine import SearchEngine
from .citation_dialog import CitationDialog
from .saved_dialog import SavedDialog
from .settings_dialog import SettingsDialog
from .theme import DARK_PALETTE, LIGHT_PALETTE, build_palette, build_stylesheet
from .whitelist_dialog import WhitelistDialog
from .widgets import ArticleCard


class _WorkerSignals(QObject):
    finished = pyqtSignal(int, object)  # req_id, SearchResult
    error = pyqtSignal(int, str)


class _SearchWorker(QRunnable):
    def __init__(self, req_id: int, engine: SearchEngine, filters: SearchFilters) -> None:
        super().__init__()
        self.req_id = req_id
        self.engine = engine
        self.filters = filters
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            res = self.engine.search(self.filters)
            self.signals.finished.emit(self.req_id, res)
        except Exception as exc:
            self.signals.error.emit(self.req_id, str(exc))


class MainWindow(QMainWindow):
    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.engine = SearchEngine(db)
        self.pool = QThreadPool.globalInstance()
        self._req_counter = 0
        self._current_page = 1
        self._last_result: Optional[SearchResult] = None
        self._dark = self.db.get_setting("theme", "light") == "dark"
        self._year_pills: list[tuple[QPushButton, Optional[int]]] = []

        self.setWindowTitle("WhiteScholar — поиск научных статей по Белому списку РЦНИ")
        self.resize(1240, 820)
        self.setMinimumSize(940, 620)
        self._icon_path = self._find_icon_path()
        if self._icon_path:
            self.setWindowIcon(QIcon(self._icon_path))

        self._build_ui()
        self._apply_theme()
        self._update_header_counts()
        self._refresh_completer()
        self._show_welcome()

        # Shortcuts
        QShortcut(QKeySequence("Ctrl+L"), self, self.search_ed.setFocus)
        QShortcut(QKeySequence("Ctrl+K"), self, self.search_ed.setFocus)

    @staticmethod
    def _find_icon_path() -> str:
        for name in ("icon.png", "icon.ico"):
            p = resource_path("assets", name)
            if os.path.exists(p):
                return p
        return ""

    def _p(self) -> dict[str, str]:
        return DARK_PALETTE if self._dark else LIGHT_PALETTE

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Top Header ---
        header = QFrame()
        header.setObjectName("headerBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 12, 20, 12)
        hl.setSpacing(12)

        brand_row = QWidget()
        brand_row.setStyleSheet("background: transparent;")
        br_l = QHBoxLayout(brand_row)
        br_l.setContentsMargins(0, 0, 6, 0)
        br_l.setSpacing(9)

        if self._icon_path:
            icon_lbl = QLabel()
            icon_lbl.setStyleSheet("background: transparent;")
            pm = QPixmap(self._icon_path).scaled(
                36, 36,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            icon_lbl.setPixmap(pm)
            icon_lbl.setFixedSize(36, 36)
            br_l.addWidget(icon_lbl)

        brand_box = QWidget()
        brand_box.setStyleSheet("background: transparent;")
        bl = QVBoxLayout(brand_box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        logo = QLabel("WhiteScholar")
        logo.setStyleSheet("font-size: 21px; font-weight: 800; letter-spacing: -0.5px;")
        self.logo_lbl = logo
        sub = QLabel("Белый список РЦНИ")
        sub.setStyleSheet("font-size: 10.5px; font-weight: 600; color: #137333;")
        self.sub_lbl = sub
        bl.addWidget(logo)
        bl.addWidget(sub)
        br_l.addWidget(brand_box)
        hl.addWidget(brand_row)

        self.search_ed = QLineEdit()
        self.search_ed.setObjectName("searchInput")
        self.search_ed.setPlaceholderText("Поиск статей, авторов, DOI, ключевых слов (RU / EN)…")
        self.search_ed.setClearButtonEnabled(True)
        self.search_ed.returnPressed.connect(lambda: self.run_search(reset_page=True))
        self.completer = QCompleter()
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.search_ed.setCompleter(self.completer)
        hl.addWidget(self.search_ed, 1)

        self.search_btn = QPushButton("Найти")
        self.search_btn.setObjectName("primaryBtn")
        self.search_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.search_btn.clicked.connect(lambda: self.run_search(reset_page=True))
        hl.addWidget(self.search_btn)

        self.saved_btn = QPushButton("★ Список (0)")
        self.saved_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.saved_btn.setToolTip("Открыть сохранённые статьи и экспорт списка литературы")
        self.saved_btn.clicked.connect(self._open_saved)
        hl.addWidget(self.saved_btn)

        self.wl_btn = QPushButton("Белый список")
        self.wl_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.wl_btn.setToolTip("Управление Белым списком РЦНИ, импорт CSV/JSON/XLSX")
        self.wl_btn.clicked.connect(lambda: self._open_whitelist(""))
        hl.addWidget(self.wl_btn)

        settings_btn = QPushButton("⚙")
        settings_btn.setFixedWidth(36)
        settings_btn.setToolTip("Настройки API и кэша")
        settings_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        settings_btn.clicked.connect(self._open_settings)
        hl.addWidget(settings_btn)

        self.theme_btn = QPushButton("☾")
        self.theme_btn.setFixedWidth(36)
        self.theme_btn.setToolTip("Переключить светлую / тёмную тему")
        self.theme_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.theme_btn.clicked.connect(self._toggle_theme)
        hl.addWidget(self.theme_btn)

        root_layout.addWidget(header)

        # Progress bar (indeterminate during search)
        self.progress = QProgressBar()
        self.progress.setMaximumHeight(3)
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.progress.setStyleSheet("QProgressBar { border: none; background: transparent; } QProgressBar::chunk { background: #1A73E8; }")
        root_layout.addWidget(self.progress)

        # --- Body: Sidebar + Results ---
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left sidebar (scrollable)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(262)
        sb_outer = QVBoxLayout(sidebar)
        sb_outer.setContentsMargins(0, 0, 0, 0)

        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_content = QWidget()
        sb_content.setStyleSheet("background: transparent;")
        sl = QVBoxLayout(sb_content)
        sl.setContentsMargins(16, 14, 16, 18)
        sl.setSpacing(10)

        def section_title(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet("font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; color: #5F6B7A; margin-top: 6px;")
            return lbl

        # Whitelist Mode
        sl.addWidget(section_title("Белый список РЦНИ"))
        self.strict_cb = QCheckBox("Только из Белого списка")
        self.strict_cb.setToolTip("Показывать строго статьи из журналов с уровнем 1–4 в загруженной базе БС")
        self.strict_cb.toggled.connect(self._on_filter_changed)
        sl.addWidget(self.strict_cb)

        self.lvl_cbs: dict[int, QCheckBox] = {}
        lvl_labels = {
            1: "Уровень 1 (высший)",
            2: "Уровень 2",
            3: "Уровень 3",
            4: "Уровень 4",
        }
        for lv in (1, 2, 3, 4):
            cb = QCheckBox(lvl_labels[lv])
            cb.setChecked(True)
            cb.toggled.connect(self._on_filter_changed)
            self.lvl_cbs[lv] = cb
            sl.addWidget(cb)

        # Language
        sl.addWidget(section_title("Язык публикаций"))
        self.lang_cb = QComboBox()
        self.lang_cb.addItem("Русский + Английский", "ru_en")
        self.lang_cb.addItem("Только русский (RU)", "ru")
        self.lang_cb.addItem("Только английский (EN)", "en")
        self.lang_cb.addItem("Все языки", "all")
        self.lang_cb.currentIndexChanged.connect(self._on_filter_changed)
        sl.addWidget(self.lang_cb)

        # Sort
        sl.addWidget(section_title("Сортировка"))
        self.sort_cb = QComboBox()
        self.sort_cb.addItem("По релевантности и БС", "relevance")
        self.sort_cb.addItem("Сначала высокий уровень БС", "whitelist")
        self.sort_cb.addItem("По числу цитирований", "citations")
        self.sort_cb.addItem("Сначала новые", "year")
        self.sort_cb.currentIndexChanged.connect(self._on_filter_changed)
        sl.addWidget(self.sort_cb)

        # Period
        sl.addWidget(section_title("Период публикации"))
        yr_pills_row = QHBoxLayout()
        yr_pills_row.setSpacing(4)
        cur_year = _dt.date.today().year
        for text, y_from in [("Всё", None), (f"{cur_year - 2}+", cur_year - 2), (f"{cur_year - 5}+", cur_year - 5), (f"{cur_year - 10}+", cur_year - 10)]:
            btn = QPushButton(text)
            btn.setObjectName("yearPill")
            btn.setCheckable(True)
            btn.setChecked(y_from is None)
            btn.clicked.connect(lambda _chk, yf=y_from, b=btn: self._select_year_pill(yf, b))
            self._year_pills.append((btn, y_from))
            yr_pills_row.addWidget(btn)
        sl.addLayout(yr_pills_row)

        yr_row = QHBoxLayout()
        self.year_from_sp = QSpinBox()
        self.year_from_sp.setRange(0, cur_year + 1)
        self.year_from_sp.setSpecialValueText("С года")
        self.year_from_sp.setValue(0)
        self.year_to_sp = QSpinBox()
        self.year_to_sp.setRange(0, cur_year + 1)
        self.year_to_sp.setSpecialValueText("По год")
        self.year_to_sp.setValue(0)
        yr_row.addWidget(self.year_from_sp)
        yr_row.addWidget(self.year_to_sp)
        sl.addLayout(yr_row)

        # Extra filters
        sl.addWidget(section_title("Дополнительно"))
        self.oa_cb = QCheckBox("Только Open Access (PDF)")
        self.oa_cb.toggled.connect(self._on_filter_changed)
        sl.addWidget(self.oa_cb)

        self.no_preprint_cb = QCheckBox("Скрывать препринты (arXiv)")
        self.no_preprint_cb.toggled.connect(self._on_filter_changed)
        sl.addWidget(self.no_preprint_cb)

        self.journal_ed = QLineEdit()
        self.journal_ed.setPlaceholderText("Журнал или ISSN…")
        self.journal_ed.setClearButtonEnabled(True)
        self.journal_ed.returnPressed.connect(lambda: self.run_search(reset_page=True))
        sl.addWidget(self.journal_ed)

        # Sources
        sl.addWidget(section_title("Источники"))
        self.src_cbs: dict[str, QCheckBox] = {}
        for sid, label, checked in [
            ("openalex", "OpenAlex (RU + EN)", True),
            ("doaj", "DOAJ (Open Access)", True),
            ("arxiv", "arXiv (препринты)", True),
            ("crossref", "Crossref (опционально)", False),
            ("semanticscholar", "Semantic Scholar (API ключ)", False),
        ]:
            cb = QCheckBox(label)
            cb.setChecked(checked)
            self.src_cbs[sid] = cb
            sl.addWidget(cb)

        apply_btn = QPushButton("Применить фильтры")
        apply_btn.setObjectName("primaryBtnSmall")
        apply_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        apply_btn.clicked.connect(lambda: self.run_search(reset_page=True))
        sl.addWidget(apply_btn)

        sl.addStretch()
        sb_scroll.setWidget(sb_content)
        sb_outer.addWidget(sb_scroll)
        body.addWidget(sidebar)

        # Right Results Area
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        self.results_scroll = QScrollArea()
        self.results_scroll.setWidgetResizable(True)
        self.results_container = QWidget()
        self.results_container.setStyleSheet("background: transparent;")
        self.results_layout = QVBoxLayout(self.results_container)
        self.results_layout.setContentsMargins(24, 18, 24, 24)
        self.results_layout.setSpacing(12)
        self.results_scroll.setWidget(self.results_container)
        rl.addWidget(self.results_scroll, 1)

        body.addWidget(right, 1)
        root_layout.addLayout(body, 1)

    def _apply_theme(self) -> None:
        pal = build_palette(self._dark)
        app = QApplication.instance()
        if app is not None:
            app.setPalette(pal)
        self.setStyleSheet(build_stylesheet(self._dark))
        p = self._p()
        popup_css = (
            f"QAbstractItemView {{ background-color: {p['surface']}; color: {p['text']}; "
            f"border: 1px solid {p['border_strong']}; border-radius: 6px; padding: 3px; outline: 0px; }}"
            f"QAbstractItemView::item {{ background-color: {p['surface']}; color: {p['text']}; padding: 6px 10px; }}"
            f"QAbstractItemView::item:hover {{ background-color: {p['surface_alt']}; color: {p['text']}; }}"
            f"QAbstractItemView::item:selected {{ background-color: {p['accent_soft']}; color: {p['text']}; }}"
        )
        for cb in (self.lang_cb, self.sort_cb):
            view = cb.view()
            view.setPalette(pal)
            view.setAutoFillBackground(True)
            view.setStyleSheet(popup_css)
            container = view.window()
            if container is not None and container is not self:
                container.setPalette(pal)
                container.setAutoFillBackground(True)
                container.setStyleSheet(f"background-color: {p['surface']}; border: none;")
        self.logo_lbl.setStyleSheet(f"font-size: 21px; font-weight: 800; letter-spacing: -0.5px; color: {p['accent']};")
        self.sub_lbl.setStyleSheet(f"font-size: 10.5px; font-weight: 600; color: {p['meta_green']};")
        self.theme_btn.setText("☀" if self._dark else "☾")
        if self._last_result is not None and self.search_ed.text().strip():
            self._render_results(self._last_result)
        else:
            self._show_welcome()

    def _toggle_theme(self) -> None:
        self._dark = not self._dark
        self.db.set_setting("theme", "dark" if self._dark else "light")
        self._apply_theme()

    def _update_header_counts(self) -> None:
        bm_cnt = len(self.db.list_bookmark_uids())
        wl_cnt = self.db.get_whitelist_stats()["total"]
        self.saved_btn.setText(f"★ Список ({bm_cnt})")
        self.wl_btn.setText(f"Белый список ({wl_cnt})")

    def _refresh_completer(self) -> None:
        hist = self.db.get_history(20)
        self.completer.setModel(QStringListModel(hist))

    def _select_year_pill(self, y_from: Optional[int], clicked_btn: QPushButton) -> None:
        for b, _ in self._year_pills:
            b.setChecked(b is clicked_btn)
        self.year_from_sp.setValue(y_from if y_from else 0)
        self.year_to_sp.setValue(0)
        if self.search_ed.text().strip():
            self.run_search(reset_page=True)

    def _on_filter_changed(self) -> None:
        if self.search_ed.text().strip():
            self.run_search(reset_page=True)

    def _clear_results_area(self) -> None:
        while self.results_layout.count():
            item = self.results_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _show_welcome(self) -> None:
        self._clear_results_area()
        p = self._p()
        st = self.db.get_whitelist_stats()
        bl = st["by_level"]

        self.results_layout.addStretch(1)

        hero = QWidget()
        hero.setStyleSheet("background: transparent;")
        hl = QVBoxLayout(hero)
        hl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.setSpacing(14)

        title = QLabel("Быстрый поиск научных статей\nпо Белому списку РЦНИ")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"font-size: 28px; font-weight: 800; color: {p['text']}; line-height: 1.25;")
        hl.addWidget(title)

        desc = QLabel(
            "Ищите русскоязычные (ВАК / RSCI / РЦНИ) и международные публикации (OpenAlex, DOAJ, arXiv),\n"
            "автоматически проверяйте уровень журнала и копируйте ссылки по ГОСТ Р 7.0.100-2018, ГОСТ Р 7.0.5-2008, BibTeX, APA и IEEE."
        )
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setStyleSheet(f"font-size: 13.5px; color: {p['text_muted']};")
        hl.addWidget(desc)

        # Suggested queries
        chips_label = QLabel("Популярные запросы:")
        chips_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        chips_label.setStyleSheet(f"font-size: 12px; color: {p['text_muted']}; margin-top: 8px;")
        hl.addWidget(chips_label)

        for row_queries in [
            ["машинное обучение", "нейронные сети в медицине", "экономическая безопасность"],
            ["цифровизация образования", "large language models", "quantum computing"],
        ]:
            row = QHBoxLayout()
            row.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.setSpacing(8)
            for q in row_queries:
                btn = QPushButton(q)
                btn.setObjectName("chipBtn")
                btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                btn.clicked.connect(lambda _chk, qq=q: self._quick_search(qq))
                row.addWidget(btn)
            hl.addLayout(row)

        stat_box = QFrame()
        stat_box.setObjectName("statBar")
        stat_box.setMaximumWidth(640)
        sbl = QHBoxLayout(stat_box)
        sbl.setContentsMargins(16, 10, 16, 10)
        stat_lbl = QLabel(
            f"<b>База Белого списка:</b> {st['total']} журналов (РФ: {st['ru']}, зарубежных: {st['intl']})  ·  "
            f"Ур.1: {bl.get(1, 0)}  ·  Ур.2: {bl.get(2, 0)}  ·  Ур.3: {bl.get(3, 0)}"
        )
        stat_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stat_lbl.setStyleSheet(f"color: {p['text_muted']}; font-size: 12px;")
        sbl.addWidget(stat_lbl)
        hl.addWidget(stat_box, alignment=Qt.AlignmentFlag.AlignCenter)

        imp_link = QPushButton("Загрузить полный официальный Белый список (CSV / JSON / XLSX)…")
        imp_link.setObjectName("cardAction")
        imp_link.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        imp_link.clicked.connect(lambda: self._open_whitelist(""))
        hl.addWidget(imp_link, alignment=Qt.AlignmentFlag.AlignCenter)

        self.results_layout.addWidget(hero)
        self.results_layout.addStretch(2)

    def _quick_search(self, query: str) -> None:
        self.search_ed.setText(query)
        self.run_search(reset_page=True)

    def _collect_filters(self) -> SearchFilters:
        levels = [lv for lv, cb in self.lvl_cbs.items() if cb.isChecked()]
        sources = [sid for sid, cb in self.src_cbs.items() if cb.isChecked()]
        if not sources:
            sources = ["openalex"]
            self.src_cbs["openalex"].setChecked(True)
        y1 = self.year_from_sp.value() or None
        y2 = self.year_to_sp.value() or None
        return SearchFilters(
            query=self.search_ed.text().strip(),
            lang_mode=self.lang_cb.currentData(),
            strict_whitelist=self.strict_cb.isChecked(),
            levels=levels if levels else [1, 2, 3, 4],
            year_from=y1,
            year_to=y2,
            oa_only=self.oa_cb.isChecked(),
            hide_preprints=self.no_preprint_cb.isChecked(),
            sort_by=self.sort_cb.currentData(),
            sources=sources,
            journal_filter=self.journal_ed.text().strip(),
            per_page=25,
            page=self._current_page,
        )

    def run_search(self, reset_page: bool = True) -> None:
        query = self.search_ed.text().strip()
        if not query:
            self._show_welcome()
            return
        if reset_page:
            self._current_page = 1

        filters = self._collect_filters()
        self._req_counter += 1
        req_id = self._req_counter

        self.progress.setVisible(True)
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Поиск…")

        worker = _SearchWorker(req_id, self.engine, filters)
        worker.signals.finished.connect(self._on_search_done)
        worker.signals.error.connect(self._on_search_error)
        self.pool.start(worker)

    def _on_search_done(self, req_id: int, res: SearchResult) -> None:
        if req_id != self._req_counter:
            return
        self.progress.setVisible(False)
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Найти")
        self._last_result = res
        self._refresh_completer()
        self._render_results(res)
        self.results_scroll.verticalScrollBar().setValue(0)

    def _on_search_error(self, req_id: int, message: str) -> None:
        if req_id != self._req_counter:
            return
        self.progress.setVisible(False)
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Найти")
        self._clear_results_area()
        err = QFrame()
        err.setObjectName("warnBanner")
        el = QVBoxLayout(err)
        lbl = QLabel(f"Ошибка при выполнении поиска: {message}")
        lbl.setWordWrap(True)
        el.addWidget(lbl)
        self.results_layout.addWidget(err)
        self.results_layout.addStretch()

    def _render_results(self, res: SearchResult) -> None:
        self._clear_results_area()
        p = self._p()

        # Summary strip
        stat = QFrame()
        stat.setObjectName("statBar")
        sl = QHBoxLayout(stat)
        sl.setContentsMargins(14, 9, 14, 9)
        cache_tag = " · из кэша" if res.from_cache else ""
        summary = (
            f"Найдено: <b>{len(res.articles)}</b> (всего в базах ≈ {res.total_found:,})  ·  "
            f"В Белом списке: <b style='color:{p['meta_green']};'>{res.whitelisted_count}</b>  ·  "
            f"{res.elapsed_ms} мс{cache_tag}"
        ).replace(",", " ")
        sum_lbl = QLabel(summary)
        sum_lbl.setStyleSheet("font-size: 12.5px;")
        sl.addWidget(sum_lbl)
        sl.addStretch()

        if res.source_stats:
            src_txt = "  |  ".join(f"{k}: {v}" for k, v in res.source_stats.items())
            srcl = QLabel(src_txt)
            srcl.setStyleSheet(f"color: {p['text_muted']}; font-size: 11.5px;")
            sl.addWidget(srcl)
        self.results_layout.addWidget(stat)

        # Warnings banner (e.g. Crossref 429)
        if res.warnings:
            wb = QFrame()
            wb.setObjectName("warnBanner")
            wbl = QVBoxLayout(wb)
            wbl.setContentsMargins(12, 8, 12, 8)
            wl = QLabel("⚠ " + "  •  ".join(res.warnings))
            wl.setWordWrap(True)
            wl.setStyleSheet("font-size: 12px;")
            wbl.addWidget(wl)
            self.results_layout.addWidget(wb)

        # Empty state
        if not res.articles:
            empty = QLabel(
                "По текущим фильтрам статьи не найдены.\n"
                "Попробуйте снять режим «Только из Белого списка», расширить период или изменить запрос."
            )
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"color: {p['text_muted']}; font-size: 14px; padding: 48px 16px;")
            self.results_layout.addWidget(empty)
            self.results_layout.addStretch()
            return

        # Cards
        saved_uids = self.db.list_bookmark_uids()
        for art in res.articles:
            card = ArticleCard(art, is_saved=(art.uid in saved_uids), dark=self._dark)
            card.cite_requested.connect(self._open_cite_dialog)
            card.bookmark_toggled.connect(self._on_bookmark_toggled)
            card.journal_clicked.connect(self._open_whitelist)
            self.results_layout.addWidget(card)

        # Pagination
        pg_row = QHBoxLayout()
        pg_row.addStretch()
        prev_btn = QPushButton("← Назад")
        prev_btn.setEnabled(self._current_page > 1)
        prev_btn.clicked.connect(self._prev_page)
        pg_row.addWidget(prev_btn)

        pg_lbl = QLabel(f"Страница {self._current_page}")
        pg_lbl.setStyleSheet(f"color: {p['text_muted']}; padding: 0 12px; font-weight: 600;")
        pg_row.addWidget(pg_lbl)

        next_btn = QPushButton("Дальше →")
        next_btn.setEnabled(len(res.articles) >= 5)
        next_btn.clicked.connect(self._next_page)
        pg_row.addWidget(next_btn)
        pg_row.addStretch()
        self.results_layout.addLayout(pg_row)
        self.results_layout.addStretch()

    def _prev_page(self) -> None:
        if self._current_page > 1:
            self._current_page -= 1
            self.run_search(reset_page=False)

    def _next_page(self) -> None:
        self._current_page += 1
        self.run_search(reset_page=False)

    def _open_cite_dialog(self, article: Article) -> None:
        dlg = CitationDialog(article, self)
        dlg.exec()

    def _on_bookmark_toggled(self, article: Article, is_saved: bool) -> None:
        if is_saved:
            self.db.save_bookmark(article)
        else:
            self.db.remove_bookmark(article.uid)
        self._update_header_counts()

    def _open_saved(self) -> None:
        dlg = SavedDialog(self.db, self)
        dlg.bookmarks_changed.connect(self._after_bookmarks_changed)
        dlg.exec()

    def _after_bookmarks_changed(self) -> None:
        self._update_header_counts()
        if self._last_result is not None and self.search_ed.text().strip():
            self._render_results(self._last_result)

    def _open_whitelist(self, initial_query: str = "") -> None:
        dlg = WhitelistDialog(self.db, initial_query=initial_query, parent=self)
        dlg.whitelist_changed.connect(self._after_whitelist_changed)
        dlg.exec()

    def _after_whitelist_changed(self) -> None:
        self._update_header_counts()
        if self._last_result is not None and self.search_ed.text().strip():
            self.engine.match_whitelist(self._last_result.articles)
            self._last_result.whitelisted_count = sum(
                1 for a in self._last_result.articles if a.whitelist_level in (1, 2, 3, 4)
            )
            self._render_results(self._last_result)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.db, self)
        dlg.exec()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.db.close()
        super().closeEvent(event)
