"""Клиент DOAJ API (рецензируемые журналы открытого доступа)."""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import quote

import requests

from ..db import normalize_issn
from ..models import Article, SearchFilters

API_BASE = "https://doaj.org/api/search/articles/"


def search_doaj(filters: SearchFilters, page_size: int = 15, timeout: int = 10) -> tuple[list[Article], int]:
    q = filters.query.strip()
    if not q:
        return [], 0

    url = API_BASE + quote(q, safe="")
    params = {
        "page": max(filters.page, 1),
        "pageSize": min(page_size, 30),
    }
    resp = requests.get(
        url,
        params=params,
        headers={"User-Agent": "WhiteScholar/1.0"},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    total = int(data.get("total") or 0)

    articles: list[Article] = []
    for item in data.get("results") or []:
        bib = item.get("bibjson") or {}
        title = re.sub(r"\s+", " ", (bib.get("title") or "")).strip()
        if not title:
            continue

        year_raw = bib.get("year")
        year: Optional[int] = int(year_raw) if str(year_raw or "").isdigit() else None
        if filters.year_from and year and year < filters.year_from:
            continue
        if filters.year_to and year and year > filters.year_to:
            continue

        authors = [a.get("name", "").strip() for a in (bib.get("author") or []) if a.get("name")]
        jinfo = bib.get("journal") or {}
        journal = (jinfo.get("title") or "").strip()
        publisher = (jinfo.get("publisher") or "").strip()

        issns: list[str] = []
        for raw in (jinfo.get("issns") or []):
            ni = normalize_issn(raw)
            if ni and ni not in issns:
                issns.append(ni)

        doi = ""
        for ident in bib.get("identifier") or []:
            if (ident.get("type") or "").lower() == "doi":
                doi = (ident.get("id") or "").strip()
            elif (ident.get("type") or "").lower() in ("pissn", "eissn", "issn"):
                ni = normalize_issn(ident.get("id"))
                if ni and ni not in issns:
                    issns.append(ni)

        url_link = ""
        pdf_url = ""
        for lk in bib.get("link") or []:
            href = (lk.get("url") or "").strip()
            ct = (lk.get("content_type") or "").lower()
            if not href:
                continue
            if not url_link:
                url_link = href
            if "pdf" in ct or href.lower().endswith(".pdf"):
                pdf_url = href

        langs = [str(l).lower() for l in (jinfo.get("language") or [])]
        lang = "ru" if any(l in ("ru", "rus", "russian") for l in langs) else (langs[0][:2] if langs else "")
        if filters.lang_mode == "ru" and lang and lang != "ru":
            # Keep if title is Cyrillic
            if not re.search(r"[А-Яа-яЁё]", title):
                continue

        sp = str(bib.get("start_page") or "").strip()
        ep = str(bib.get("end_page") or "").strip()
        pages = f"{sp}-{ep}" if (sp and ep and sp != ep) else (sp or ep)

        articles.append(
            Article(
                uid=f"doaj:{item.get('id', hash(title))}",
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                issns=issns,
                volume=str(jinfo.get("volume") or "").strip(),
                issue=str(jinfo.get("number") or "").strip(),
                pages=pages,
                doi=doi,
                url=url_link or (f"https://doi.org/{doi}" if doi else ""),
                pdf_url=pdf_url,
                abstract=re.sub(r"\s+", " ", (bib.get("abstract") or "")).strip(),
                cited_by_count=0,
                is_oa=True,
                is_preprint=False,
                language=lang,
                source_api="doaj",
                work_type="article",
                publisher=publisher,
            )
        )
    return articles, total
