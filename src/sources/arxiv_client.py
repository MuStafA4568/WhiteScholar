"""Клиент arXiv API (препринты с прямыми ссылками на PDF)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Optional

import requests

from ..models import Article, SearchFilters

API_URL = "https://export.arxiv.org/api/query"
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
    "opensearch": "http://a9.com/-/spec/opensearch/1.1/",
}


def _has_cyrillic(text: str) -> bool:
    return bool(re.search(r"[А-Яа-яЁё]", text or ""))


def search_arxiv(filters: SearchFilters, max_results: int = 12, timeout: int = 10) -> tuple[list[Article], int]:
    # arXiv is primarily English; skip if strictly Russian mode and Cyrillic query
    if filters.hide_preprints or filters.lang_mode == "ru":
        return [], 0
    q = filters.query.strip()
    if not q or _has_cyrillic(q):
        return [], 0

    sort_by = "submittedDate" if filters.sort_by == "year" else "relevance"
    start = max(filters.page - 1, 0) * max_results

    params = {
        "search_query": f"all:{q}",
        "start": start,
        "max_results": max_results,
        "sortBy": sort_by,
        "sortOrder": "descending",
    }
    resp = requests.get(
        API_URL,
        params=params,
        headers={"User-Agent": "WhiteScholar/1.0"},
        timeout=timeout,
    )
    resp.raise_for_status()

    root = ET.fromstring(resp.text)
    total_el = root.find("opensearch:totalResults", NS)
    total = int(total_el.text) if (total_el is not None and (total_el.text or "").isdigit()) else 0

    articles: list[Article] = []
    for entry in root.findall("atom:entry", NS):
        title_el = entry.find("atom:title", NS)
        title = re.sub(r"\s+", " ", (title_el.text or "")).strip() if title_el is not None else ""
        if not title:
            continue

        id_el = entry.find("atom:id", NS)
        entry_id = (id_el.text or "").strip() if id_el is not None else ""
        arxiv_id = entry_id.split("/abs/")[-1] if "/abs/" in entry_id else entry_id

        pub_el = entry.find("atom:published", NS)
        year: Optional[int] = None
        if pub_el is not None and pub_el.text and len(pub_el.text) >= 4 and pub_el.text[:4].isdigit():
            year = int(pub_el.text[:4])

        if filters.year_from and year and year < filters.year_from:
            continue
        if filters.year_to and year and year > filters.year_to:
            continue

        authors = []
        for a in entry.findall("atom:author", NS):
            n = a.find("atom:name", NS)
            if n is not None and n.text:
                authors.append(n.text.strip())

        sum_el = entry.find("atom:summary", NS)
        abstract = re.sub(r"\s+", " ", (sum_el.text or "")).strip() if sum_el is not None else ""

        pdf_url = ""
        for link in entry.findall("atom:link", NS):
            if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
                pdf_url = link.attrib.get("href", "")
                break
        if not pdf_url and arxiv_id:
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

        doi_el = entry.find("arxiv:doi", NS)
        doi = (doi_el.text or "").strip() if doi_el is not None else ""
        jref_el = entry.find("arxiv:journal_ref", NS)
        jref = (jref_el.text or "").strip() if jref_el is not None else ""

        cat_el = entry.find("arxiv:primary_category", NS)
        cat = cat_el.attrib.get("term", "") if cat_el is not None else ""
        journal_label = jref if jref else (f"arXiv preprint ({cat})" if cat else "arXiv preprint")

        articles.append(
            Article(
                uid=f"arxiv:{arxiv_id}",
                title=title,
                authors=authors,
                year=year,
                journal=journal_label,
                doi=doi,
                url=entry_id,
                pdf_url=pdf_url,
                abstract=abstract,
                cited_by_count=0,
                is_oa=True,
                is_preprint=True,
                language="en",
                source_api="arxiv",
                work_type="preprint",
                publisher="arXiv",
            )
        )
    return articles, total
