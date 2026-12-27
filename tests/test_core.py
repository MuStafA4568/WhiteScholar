"""Тесты ядра WhiteScholar: цитирование, Белый список, импорт CSV/JSON/XLSX, живой поиск и UI smoke-тест."""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.citations import (
    format_apa7,
    format_bibtex,
    format_gost_2008,
    format_gost_2018,
    format_ieee,
    format_ris,
)
from src.db import Database, extract_issns, normalize_issn
from src.models import Article, SearchFilters
from src.search_engine import SearchEngine


def test_issn_utils() -> None:
    assert normalize_issn("00428736") == "0042-8736"
    assert normalize_issn(" 0042–8736 ") == "0042-8736"
    assert normalize_issn("1234-567x") == "1234-567X"
    assert normalize_issn("bad") == ""
    assert extract_issns("0042-8736; 19998619, invalid") == ["0042-8736", "1999-8619"]
    print("[OK] test_issn_utils")


def test_citations_ru_and_en() -> None:
    ru_1 = Article(
        uid="t1",
        title="Методы машинного обучения в экономическом анализе",
        authors=["Иван Петрович Иванов"],
        year=2024,
        journal="Вопросы экономики",
        issns=["0042-8736"],
        volume="10",
        issue="2",
        pages="45-62",
        doi="10.32609/0042-8736-2024-2-45-62",
        language="ru",
        whitelist_level=1,
    )
    g2018 = format_gost_2018(ru_1)
    assert "Иванов, И. П." in g2018
    assert "Вопросы экономики" in g2018
    assert "Т. 10" in g2018 and "№ 2" in g2018 and "С. 45–62" in g2018
    assert "DOI 10.32609/0042-8736-2024-2-45-62" in g2018

    g2008 = format_gost_2008(ru_1)
    assert "Иванов И. П." in g2008 and "DOI:" in g2008

    bib = format_bibtex(ru_1)
    assert "@article{ivanov2024" in bib
    assert "note      = {Белый список РЦНИ, Уровень 1}" in bib

    # 4+ authors rule
    ru_4 = Article(
        uid="t2",
        title="Глубокое обучение для анализа медицинских изображений",
        authors=["Анна Сидорова", "Петр Смирнов", "Ольга Волкова", "Сергей Орлов"],
        year=2025,
        journal="Информационные технологии",
        pages="12-20",
        language="ru",
    )
    g2018_4 = format_gost_2018(ru_4)
    assert g2018_4.startswith("Глубокое обучение для анализа медицинских изображений /")
    assert "[и др.]" in g2018_4

    en = Article(
        uid="t3",
        title="Attention Is All You Need",
        authors=["Ashish Vaswani", "Noam Shazeer"],
        year=2017,
        journal="Advances in Neural Information Processing Systems",
        volume="30",
        pages="5998-6008",
        doi="10.48550/arXiv.1706.03762",
        language="en",
    )
    assert "Vaswani, A., & Shazeer, N. (2017)." in format_apa7(en)
    assert "A. Vaswani and N. Shazeer," in format_ieee(en)
    assert "TY  - JOUR" in format_ris(en) and "ER  - " in format_ris(en)
    print("[OK] test_citations_ru_and_en")


def test_db_seed_and_importers() -> None:
    with tempfile.TemporaryDirectory() as td:
        db_path = os.path.join(td, "test.db")
        db = Database(db_path)
        st = db.get_whitelist_stats()
        assert st["total"] >= 250, f"Expected >=250 seed journals, got {st['total']}"
        print(f"[OK] Seed loaded: {st['total']} journals (RU: {st['ru']}, Intl: {st['intl']})")

        # Lookup a real flagship journal (Voprosy Ekonomiki)
        j = db.lookup_journal(["0042-8736"])
        assert j is not None and j.is_whitelisted

        # Test Russian CP1251 CSV import with official-like headers
        csv_path = os.path.join(td, "rcsi_test.csv")
        with open(csv_path, "w", encoding="cp1251") as f:
            f.write("Название;ISSN;eISSN;Уровень БС;Базы;Страна\n")
            f.write("Тестовый Вестник РАН;1111-2222;3333-4444;Уровень 2;RSCI, ВАК;Россия\n")
            f.write("Excluded Journal;5555-6666;;1;;US\n")
        cnt = db.import_file(csv_path)
        assert cnt == 2
        jt = db.lookup_journal(["3333-4444"])
        assert jt is not None and jt.level == 2 and jt.rsci and jt.vak and jt.country == "RU"

        # Test XLSX import
        import openpyxl
        xlsx_path = os.path.join(td, "rcsi_test.xlsx")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["title", "print_issn", "online_issn", "level", "scopus", "state"])
        ws.append(["Excel Verified Journal", "7777-8888", "9999-000X", 1, "yes", "active"])
        wb.save(xlsx_path)
        assert db.import_file(xlsx_path) == 1
        jx = db.lookup_journal(["9999-000X"])
        assert jx is not None and jx.level == 1 and jx.scopus

        # Bookmarks & cache
        art = Article(uid="bm1", title="Test Paper", authors=["A B"], year=2025, issns=["7777-8888"])
        db.save_bookmark(art)
        assert "bm1" in db.list_bookmark_uids()
        bms = db.list_bookmarks()
        assert len(bms) == 1 and bms[0][0].whitelist_level == 1
        db.remove_bookmark("bm1")
        assert len(db.list_bookmarks()) == 0
        db.close()
    print("[OK] test_db_seed_and_importers")


def test_live_search() -> None:
    with tempfile.TemporaryDirectory() as td:
        db = Database(os.path.join(td, "live.db"))
        engine = SearchEngine(db)

        # 1. Russian search
        res_ru = engine.search(SearchFilters(query="машинное обучение", lang_mode="ru_en", sources=["openalex", "doaj"]))
        assert len(res_ru.articles) > 0, "Russian search returned 0 articles"
        print(f"[OK] Live RU search: {len(res_ru.articles)} results, {res_ru.whitelisted_count} in White List, {res_ru.elapsed_ms} ms")

        # 2. Strict White List search (Level 1-2)
        res_wl = engine.search(SearchFilters(
            query="neural networks",
            lang_mode="en",
            strict_whitelist=True,
            levels=[1, 2],
            sources=["openalex"],
        ))
        assert len(res_wl.articles) > 0, "Strict WL search returned 0 articles"
        assert all(a.whitelist_level in (1, 2) for a in res_wl.articles)
        print(f"[OK] Strict WL search (L1-2): {len(res_wl.articles)} results (all verified!), {res_wl.elapsed_ms} ms")
        sample = res_wl.articles[0]
        print(f"     Sample: [{sample.whitelist_level}] {sample.title[:60]} — {sample.journal} ({sample.year})")

        # 3. Cache hit check
        res_cached = engine.search(SearchFilters(
            query="neural networks",
            lang_mode="en",
            strict_whitelist=True,
            levels=[1, 2],
            sources=["openalex"],
        ))
        assert res_cached.from_cache
        print(f"[OK] Cache hit verified: {res_cached.elapsed_ms} ms")
        db.close()


def test_ui_smoke() -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PyQt6.QtWidgets import QApplication
    from src.ui.citation_dialog import CitationDialog
    from src.ui.main_window import MainWindow
    from src.ui.saved_dialog import SavedDialog
    from src.ui.whitelist_dialog import WhitelistDialog

    app = QApplication.instance() or QApplication(sys.argv)
    with tempfile.TemporaryDirectory() as td:
        db = Database(os.path.join(td, "ui.db"))
        win = MainWindow(db)
        win.show()

        # Render sample results & toggle theme
        sample_art = Article(
            uid="ui1",
            title="Трансформеры в обработке русского языка",
            authors=["Иван Иванов", "Мария Петрова"],
            year=2025,
            journal="Вопросы экономики",
            issns=["0042-8736"],
            volume="5",
            issue="1",
            pages="10-25",
            doi="10.1000/test",
            abstract="Тестовая аннотация научной статьи " * 15,
            cited_by_count=42,
            is_oa=True,
            pdf_url="https://example.org/paper.pdf",
            source_api="openalex",
        )
        win.engine.match_whitelist([sample_art])
        from src.models import SearchResult
        win._render_results(SearchResult([sample_art], 1, 1, {"OpenAlex": "1"}, [], 120))
        win._toggle_theme()

        c_dlg = CitationDialog(sample_art, win)
        assert c_dlg.tabs.count() == 6
        w_dlg = WhitelistDialog(db, parent=win)
        assert w_dlg.table.rowCount() > 0
        db.save_bookmark(sample_art)
        s_dlg = SavedDialog(db, parent=win)
        assert s_dlg.table.rowCount() == 1
        assert "Иванов" in s_dlg.preview.toPlainText()

        win.close()
        app.processEvents()
    print("[OK] test_ui_smoke (MainWindow, dark theme, CitationDialog, WhitelistDialog, SavedDialog)")


if __name__ == "__main__":
    test_issn_utils()
    test_citations_ru_and_en()
    test_db_seed_and_importers()
    test_live_search()
    test_ui_smoke()
    print("\nALL TESTS PASSED!")
