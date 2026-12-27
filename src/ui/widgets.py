"""Кастомные виджеты: карточка статьи, бейджи Белого списка РЦНИ, уведомления."""
from __future__ import annotations

import html
import webbrowser

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..models import Article
from .theme import DARK_PALETTE, LIGHT_PALETTE, level_badge_style


def make_badge(text: str, bg: str, fg: str, border: str, tooltip: str = "") -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"background-color: {bg}; color: {fg}; border: 1px solid {border};"
        "border-radius: 10px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
    )
    if tooltip:
        lbl.setToolTip(tooltip)
    lbl.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return lbl


class ArticleCard(QFrame):
    cite_requested = pyqtSignal(object)
    bookmark_toggled = pyqtSignal(object, bool)
    journal_clicked = pyqtSignal(str)

    def __init__(
        self,
        article: Article,
        is_saved: bool = False,
        dark: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.article = article
        self.is_saved = is_saved
        self.dark = dark
        self.p = DARK_PALETTE if dark else LIGHT_PALETTE
        self._abstract_expanded = False

        self.setObjectName("articleCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 13, 16, 11)
        layout.setSpacing(6)

        # Row 1: Badges (White list level, RSCI/VAK/Scopus/WoS, OA, preprint, source)
        badge_row = QHBoxLayout()
        badge_row.setSpacing(6)

        lvl = self.article.whitelist_level
        if lvl in (1, 2, 3, 4):
            bg, fg, br = level_badge_style(lvl, self.dark)
            star = "★ " if lvl == 1 else ""
            tip = "Входит в Белый список РЦНИ (Единый перечень)"
            if self.article.whitelist_info and self.article.whitelist_info.source == "seed_openalex":
                tip += "\n(Ориентировочный статус из базового справочника — уточните импортом с journalrank.rcsi.science)"
            badge_row.addWidget(make_badge(f"{star}БС Ур. {lvl}", bg, fg, br, tip))
        elif self.article.is_preprint:
            bg, fg, br = ("#332914", "#FDD663", "#5C4718") if self.dark else ("#FFF4E5", "#B45309", "#FCD34D")
            badge_row.addWidget(make_badge("Препринт", bg, fg, br, "Препринт (не рецензировался в журнале из БС)"))
        else:
            bg, fg, br = level_badge_style(0, self.dark)
            badge_row.addWidget(make_badge("Вне БС / не найден", bg, fg, br, "ISSN/название не найдено в загруженном Белом списке"))

        if self.article.whitelist_info:
            for tag in self.article.whitelist_info.badges_text[:3]:
                tbg = "#202A3A" if self.dark else "#F1F5F9"
                tfg = "#CBD5E1" if self.dark else "#334155"
                tbr = "#334155" if self.dark else "#CBD5E1"
                badge_row.addWidget(make_badge(tag, tbg, tfg, tbr))

        if self.article.is_oa or self.article.pdf_url:
            obg, ofg, obr = ("#123C28", "#81E6A8", "#1F6B46") if self.dark else ("#E6F4EA", "#137333", "#A8DAB5")
            badge_row.addWidget(make_badge("Open Access", obg, ofg, obr))

        badge_row.addStretch()

        src_labels = {
            "openalex": "OpenAlex",
            "doaj": "DOAJ",
            "arxiv": "arXiv",
            "crossref": "Crossref",
            "semanticscholar": "Semantic Scholar",
        }
        src_name = src_labels.get(self.article.source_api, self.article.source_api)
        if src_name:
            sl = QLabel(src_name)
            sl.setStyleSheet(f"color: {self.p['text_muted']}; font-size: 11px;")
            badge_row.addWidget(sl)
        layout.addLayout(badge_row)

        # Row 2: Title (clickable hyperlink)
        title_html = html.escape(self.article.title)
        target_url = self.article.doi_url or self.article.url or self.article.pdf_url
        title_lbl = QLabel()
        title_lbl.setWordWrap(True)
        title_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        if target_url:
            title_lbl.setText(
                f'<a href="{html.escape(target_url)}" '
                f'style="color: {self.p["title"]}; text-decoration: none;">{title_html}</a>'
            )
            title_lbl.setOpenExternalLinks(True)
            title_lbl.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        else:
            title_lbl.setText(title_html)
            title_lbl.setStyleSheet(f"color: {self.p['title']};")
        title_lbl.setStyleSheet(
            f"font-size: 15.5px; font-weight: 600; color: {self.p['title']}; line-height: 1.35;"
        )
        layout.addWidget(title_lbl)

        # Row 3: Authors · Journal · Year · Vol/Issue/Pages · ISSN (Scholar green line!)
        meta_parts = []
        if self.article.authors:
            shown = self.article.authors[:4]
            auth_str = ", ".join(shown)
            if len(self.article.authors) > 4:
                auth_str += f" и др. (+{len(self.article.authors) - 4})"
            meta_parts.append(auth_str)
        if self.article.journal:
            meta_parts.append(f"<b>{html.escape(self.article.journal)}</b>")
        if self.article.year:
            meta_parts.append(str(self.article.year))
        bib_bits = []
        if self.article.volume:
            bib_bits.append(f"Т. {self.article.volume}")
        if self.article.issue:
            bib_bits.append(f"№ {self.article.issue}")
        if self.article.pages:
            bib_bits.append(f"С. {self.article.pages}")
        if bib_bits:
            meta_parts.append(", ".join(bib_bits))

        # Build safe HTML preserving bold journal name
        safe_parts = []
        for mp in meta_parts:
            if mp.startswith("<b>") and mp.endswith("</b>"):
                safe_parts.append(mp)
            else:
                safe_parts.append(html.escape(mp))
        meta_text = " — ".join(safe_parts[:2])
        if len(safe_parts) > 2:
            meta_text += ", " + ", ".join(safe_parts[2:])
        if self.article.issns:
            meta_text += f' <span style="color:{self.p["text_muted"]};">· ISSN {html.escape(self.article.issns[0])}</span>'

        meta_lbl = QLabel(meta_text)
        meta_lbl.setWordWrap(True)
        meta_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        meta_lbl.setStyleSheet(f"color: {self.p['meta_green']}; font-size: 12.5px;")
        layout.addWidget(meta_lbl)

        # Row 4: Abstract snippet (expandable)
        if self.article.abstract:
            self.abs_text = self.article.abstract.strip()
            snippet = self.abs_text if len(self.abs_text) <= 260 else self.abs_text[:257].rsplit(" ", 1)[0] + "…"
            self.abs_frame = QFrame()
            self.abs_frame.setObjectName("abstractBox")
            al = QVBoxLayout(self.abs_frame)
            al.setContentsMargins(10, 6, 10, 6)
            self.abs_lbl = QLabel(snippet)
            self.abs_lbl.setWordWrap(True)
            self.abs_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.abs_lbl.setStyleSheet(f"color: {self.p['text']}; font-size: 12.5px;")
            al.addWidget(self.abs_lbl)
            layout.addWidget(self.abs_frame)
        else:
            self.abs_text = ""
            self.abs_lbl = None

        # Row 5: Action buttons bar
        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        act_row.setContentsMargins(0, 3, 0, 0)

        cite_btn = QPushButton("” Цитировать")
        cite_btn.setObjectName("cardAction")
        cite_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        cite_btn.setToolTip("Сгенерировать ссылку: ГОСТ 2018, ГОСТ 2008, BibTeX, APA 7, IEEE")
        cite_btn.clicked.connect(lambda: self.cite_requested.emit(self.article))
        act_row.addWidget(cite_btn)

        self.save_btn = QPushButton()
        self.save_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._update_save_btn()
        self.save_btn.clicked.connect(self._on_toggle_save)
        act_row.addWidget(self.save_btn)

        if self.article.cited_by_count > 0:
            c_lbl = QLabel(f"Цитирований: {self.article.cited_by_count:,}".replace(",", " "))
            c_lbl.setStyleSheet(f"color: {self.p['text_muted']}; font-size: 12px; padding: 0 6px;")
            act_row.addWidget(c_lbl)

        if self.abs_text and len(self.abs_text) > 260:
            self.expand_btn = QPushButton("Аннотация ▾")
            self.expand_btn.setObjectName("cardAction")
            self.expand_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.expand_btn.clicked.connect(self._toggle_abstract)
            act_row.addWidget(self.expand_btn)

        if self.article.journal or self.article.issns:
            j_btn = QPushButton("О журнале")
            j_btn.setObjectName("cardAction")
            j_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            query_key = self.article.issns[0] if self.article.issns else self.article.journal
            j_btn.clicked.connect(lambda: self.journal_clicked.emit(query_key))
            act_row.addWidget(j_btn)

        act_row.addStretch()

        if self.article.doi_url:
            doi_btn = QPushButton("DOI ↗")
            doi_btn.setObjectName("cardAction")
            doi_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            doi_btn.setToolTip(self.article.clean_doi)
            doi_btn.clicked.connect(lambda: webbrowser.open(self.article.doi_url))
            act_row.addWidget(doi_btn)

        if self.article.pdf_url:
            pdf_btn = QPushButton("PDF ↗")
            pdf_btn.setObjectName("pdfBtn")
            pdf_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            pdf_btn.setToolTip("Открыть полный текст PDF")
            pdf_btn.clicked.connect(lambda: webbrowser.open(self.article.pdf_url))
            act_row.addWidget(pdf_btn)

        layout.addLayout(act_row)

    def _update_save_btn(self) -> None:
        if self.is_saved:
            self.save_btn.setText("★ В списке")
            self.save_btn.setObjectName("cardActionActive")
        else:
            self.save_btn.setText("☆ Сохранить")
            self.save_btn.setObjectName("cardAction")
        self.save_btn.style().unpolish(self.save_btn)
        self.save_btn.style().polish(self.save_btn)

    def _on_toggle_save(self) -> None:
        self.is_saved = not self.is_saved
        self._update_save_btn()
        self.bookmark_toggled.emit(self.article, self.is_saved)

    def _toggle_abstract(self) -> None:
        self._abstract_expanded = not self._abstract_expanded
        if self.abs_lbl:
            if self._abstract_expanded:
                self.abs_lbl.setText(self.abs_text)
                self.expand_btn.setText("Свернуть ▴")
            else:
                snippet = self.abs_text[:257].rsplit(" ", 1)[0] + "…"
                self.abs_lbl.setText(snippet)
                self.expand_btn.setText("Аннотация ▾")
