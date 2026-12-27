"""Клиент Crossref API (опциональный источник с мягкой обработкой лимитов 429)."""
from __future__ import annotations

import re
from typing import Optional

import requests

from ..db import normalize_issn
from ..models import Article, SearchFilters

API_URL = "https://api.crossref.org/works"


def search_crossref(
    filters: SearchFilters, rows: int = 15, mailto: str = "", timeout: int = 10
) -> tuple[list[Article], int]:
    params: dict[str, object] = {
        "query": filters.query.strip(),
        "rows": min(rows, 30),
        "offset": max(filters.page - 1, 0) * rows,
    }
    if filters.year_from or filters.year_to:
        fparts = []
        if filters.year_from:
            fparts.append(f"from-pub-date:{filters.year_from}")
        if filters.year_to:
            fparts.append(f"until-pub-date:{filters.year_to}")
        params["filter"] = ",".join(fparts)
    if filters.sort_by == "citations":
        params["sort"] = "is-referenced-by-count"
        params["order"] = "desc"
    elif filters.sort_by == "year":
        params["sort"] = "published"
        params["order"] = "desc"

    ua = f"WhiteScholar/1.0 (mailto:{mailto or 'whitescholar-app@users.noreply.github.com'})"
    if mailto:
        params["mailto"] = mailto

    resp = requests.get(API_URL, params=params, headers={"User-Agent": ua}, timeout=timeout)
    if resp.status_code == 429:
        raise RuntimeError("Crossref временно ограничил запросы (HTTP 429)")
    resp.raise_for_status()

    msg = resp.json().get("message") or {}
    total = int(msg.get("total-results") or 0)

    articles: list[Article] = []
    for item in msg.get("items") or []:
        titles = item.get("title") or []
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", titles[0])).strip() if titles else ""
        if not title:
            continue

        authors = []
        for a in (item.get("author") or [])[:25]:
            given = (a.get("given") or "").strip()
            family = (a.get("family") or "").strip()
            name = f"{given} {family}".strip() or (a.get("name") or "").strip()
            if name:
                authors.append(name)

        year: Optional[int] = None
        for key in ("published-print", "published-online", "issued", "created"):
            parts = ((item.get(key) or {}).get("date-parts") or [[]])[0]
            if parts and isinstance(parts[0], int):
                year = parts[0]
                break

        container = item.get("container-title") or []
        journal = container[0].strip() if container else ""
        issns: list[str] = []
        for raw in item.get("ISSN") or []:
            ni = normalize_issn(raw)
            if ni and ni not in issns:
                issns.append(ni)

        doi = (item.get("DOI") or "").strip()
        abstract = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", item.get("abstract") or "")).strip()
        lang = (item.get("language") or "").lower()
        if not lang and re.search(r"[А-Яа-яЁё]", title):
            lang = "ru"

        pdf_url = ""
        for lk in item.get("link") or []:
            if "pdf" in (lk.get("content-type") or "").lower():
                pdf_url = (lk.get("URL") or "").strip()
                break

        articles.append(
            Article(
                uid=f"cr:{doi}" if doi else f"cr:{hash(title)}",
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                issns=issns,
                volume=str(item.get("volume") or "").strip(),
                issue=str(item.get("issue") or "").strip(),
                pages=str(item.get("page") or "").strip(),
                doi=doi,
                url=(item.get("URL") or (f"https://doi.org/{doi}" if doi else "")).strip(),
                pdf_url=pdf_url,
                abstract=abstract,
                cited_by_count=int(item.get("is-referenced-by-count") or 0),
                is_oa=bool(pdf_url),
                is_preprint=(item.get("type") == "posted-content"),
                language=lang,
                source_api="crossref",
                work_type=item.get("type") or "article",
                publisher=(item.get("publisher") or "").strip(),
            )
        )
    return articles, total
