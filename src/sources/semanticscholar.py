"""Клиент Semantic Scholar Graph API (опциональный, поддерживает API-ключ)."""
from __future__ import annotations

import requests

from ..models import Article, SearchFilters

API_URL = "https://api.semanticscholar.org/graph/v1/paper/search"


def search_semantic_scholar(
    filters: SearchFilters, limit: int = 15, api_key: str = "", timeout: int = 10
) -> tuple[list[Article], int]:
    params: dict[str, object] = {
        "query": filters.query.strip(),
        "limit": min(limit, 30),
        "offset": max(filters.page - 1, 0) * limit,
        "fields": "title,authors,year,venue,publicationVenue,externalIds,citationCount,isOpenAccess,openAccessPdf,abstract,url",
    }
    if filters.year_from or filters.year_to:
        y1 = str(filters.year_from) if filters.year_from else ""
        y2 = str(filters.year_to) if filters.year_to else ""
        params["year"] = f"{y1}-{y2}"
    if filters.oa_only:
        params["openAccessPdf"] = ""

    headers = {"User-Agent": "WhiteScholar/1.0"}
    if api_key.strip():
        headers["x-api-key"] = api_key.strip()

    resp = requests.get(API_URL, params=params, headers=headers, timeout=timeout)
    if resp.status_code == 429:
        raise RuntimeError("Semantic Scholar ограничил запросы (429). Укажите API-ключ в настройках.")
    resp.raise_for_status()
    data = resp.json()
    total = int(data.get("total") or 0)

    articles: list[Article] = []
    for p in data.get("data") or []:
        title = (p.get("title") or "").strip()
        if not title:
            continue
        authors = [(a.get("name") or "").strip() for a in (p.get("authors") or []) if a.get("name")]
        ext = p.get("externalIds") or {}
        doi = (ext.get("DOI") or "").strip()
        pv = p.get("publicationVenue") or {}
        issns = [pv["issn"]] if pv.get("issn") else []
        oa_pdf = ((p.get("openAccessPdf") or {}).get("url") or "").strip()
        journal = (p.get("venue") or pv.get("name") or "").strip()

        articles.append(
            Article(
                uid=f"s2:{p.get('paperId', hash(title))}",
                title=title,
                authors=authors,
                year=p.get("year"),
                journal=journal,
                issns=issns,
                doi=doi,
                url=(p.get("url") or (f"https://doi.org/{doi}" if doi else "")).strip(),
                pdf_url=oa_pdf,
                abstract=(p.get("abstract") or "").strip(),
                cited_by_count=int(p.get("citationCount") or 0),
                is_oa=bool(p.get("isOpenAccess") or oa_pdf),
                is_preprint="arxiv" in journal.lower() or bool(ext.get("ArXiv")),
                language="",
                source_api="semanticscholar",
                work_type="article",
            )
        )
    return articles, total
