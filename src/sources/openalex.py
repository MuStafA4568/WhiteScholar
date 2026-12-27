"""Клиент OpenAlex API (русский + английский, ISSN, цитирования, Open Access PDF)."""
from __future__ import annotations

import re
from typing import Optional

import requests

from ..db import normalize_issn
from ..models import Article, SearchFilters

API_URL = "https://api.openalex.org/works"
USER_AGENT = "WhiteScholar/1.0 (mailto:whitescholar-app@users.noreply.github.com)"


def _decode_abstract(inv_index: Optional[dict]) -> str:
    if not inv_index or not isinstance(inv_index, dict):
        return ""
    pos_map: dict[int, str] = {}
    max_pos = 0
    for word, positions in inv_index.items():
        if not isinstance(positions, list):
            continue
        for p in positions:
            if isinstance(p, int):
                pos_map[p] = word
                if p > max_pos:
                    max_pos = p
    if not pos_map:
        return ""
    tokens = [pos_map.get(i, "") for i in range(max_pos + 1)]
    text = " ".join(t for t in tokens if t)
    return re.sub(r"\s+", " ", text).strip()


def _parse_work(w: dict) -> Optional[Article]:
    title = (w.get("title") or w.get("display_name") or "").strip()
    if not title:
        return None
    title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", title)).strip()

    authors = []
    for auth in (w.get("authorships") or [])[:25]:
        name = ((auth.get("author") or {}).get("display_name") or "").strip()
        if name:
            authors.append(name)

    primary_loc = w.get("primary_location") or {}
    source = primary_loc.get("source") or {}
    journal = (source.get("display_name") or "").strip()
    publisher = (source.get("host_organization_name") or "").strip()

    issns: list[str] = []
    for raw in ([source.get("issn_l")] if source.get("issn_l") else []) + (source.get("issn") or []):
        ni = normalize_issn(raw)
        if ni and ni not in issns:
            issns.append(ni)

    # Fallback check other locations if primary has no ISSN
    if not issns:
        for loc in (w.get("locations") or [])[:3]:
            s = (loc or {}).get("source") or {}
            for raw in ([s.get("issn_l")] if s.get("issn_l") else []) + (s.get("issn") or []):
                ni = normalize_issn(raw)
                if ni and ni not in issns:
                    issns.append(ni)
            if not journal and s.get("display_name"):
                journal = str(s.get("display_name")).strip()

    biblio = w.get("biblio") or {}
    vol = str(biblio.get("volume") or "").strip()
    issue = str(biblio.get("issue") or "").strip()
    fp = str(biblio.get("first_page") or "").strip()
    lp = str(biblio.get("last_page") or "").strip()
    pages = f"{fp}-{lp}" if (fp and lp and fp != lp) else (fp or lp)

    oa = w.get("open_access") or {}
    is_oa = bool(oa.get("is_oa"))
    pdf_url = (primary_loc.get("pdf_url") or oa.get("oa_url") or "").strip()
    if not pdf_url:
        for loc in (w.get("locations") or [])[:4]:
            if loc and loc.get("pdf_url"):
                pdf_url = str(loc["pdf_url"]).strip()
                break

    landing = (primary_loc.get("landing_page_url") or "").strip()
    doi = (w.get("doi") or "").strip()
    if not doi:
        doi = str((w.get("ids") or {}).get("doi") or "").strip()

    wtype = (w.get("type") or "article").lower()
    is_preprint = wtype == "preprint" or "arxiv" in journal.lower()
    oa_id = (w.get("id") or "").split("/")[-1]

    abstract = _decode_abstract(w.get("abstract_inverted_index"))
    if abstract:
        abstract = re.sub(r"<[^>]+>", "", abstract).strip()

    return Article(
        uid=f"oa:{oa_id}" if oa_id else f"oa:{hash(title)}",
        title=title,
        authors=authors,
        year=w.get("publication_year"),
        journal=journal,
        issns=issns,
        volume=vol,
        issue=issue,
        pages=pages,
        doi=doi,
        url=landing or doi or oa.get("oa_url") or "",
        pdf_url=pdf_url,
        abstract=abstract,
        cited_by_count=int(w.get("cited_by_count") or 0),
        is_oa=is_oa,
        is_preprint=is_preprint,
        language=(w.get("language") or "").lower(),
        source_api="openalex",
        work_type=wtype,
        publisher=publisher,
    )


def search_openalex(
    filters: SearchFilters,
    language_override: Optional[str] = None,
    issn_subset: Optional[list[str]] = None,
    per_page_override: Optional[int] = None,
    timeout: int = 12,
) -> tuple[list[Article], int]:
    filter_parts: list[str] = []

    if language_override:
        filter_parts.append(f"language:{language_override}")
    elif filters.lang_mode == "ru":
        filter_parts.append("language:ru")
    elif filters.lang_mode == "en":
        filter_parts.append("language:en")

    if filters.year_from and filters.year_to:
        filter_parts.append(f"publication_year:{filters.year_from}-{filters.year_to}")
    elif filters.year_from:
        filter_parts.append(f"from_publication_date:{filters.year_from}-01-01")
    elif filters.year_to:
        filter_parts.append(f"to_publication_date:{filters.year_to}-12-31")

    if filters.oa_only:
        filter_parts.append("open_access.is_oa:true")

    if filters.hide_preprints:
        filter_parts.append("type:!preprint")

    jf = (filters.journal_filter or "").strip()
    if jf:
        ni = normalize_issn(jf)
        if ni:
            filter_parts.append(f"primary_location.source.issn:{ni}")
    elif issn_subset:
        chunk = [i for i in issn_subset[:75] if i]
        if chunk:
            filter_parts.append(f"primary_location.source.issn:{'|'.join(chunk)}")

    sort_map = {
        "citations": "cited_by_count:desc",
        "year": "publication_date:desc",
        "relevance": "relevance_score:desc",
        "whitelist": "cited_by_count:desc",
    }

    params: dict[str, object] = {
        "search": filters.query.strip(),
        "per-page": min(per_page_override or max(filters.per_page, 30), 100),
        "page": max(filters.page, 1),
        "sort": sort_map.get(filters.sort_by, "relevance_score:desc"),
        "mailto": "whitescholar-app@users.noreply.github.com",
    }
    if filter_parts:
        params["filter"] = ",".join(filter_parts)

    resp = requests.get(
        API_URL,
        params=params,
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()
    total = int((data.get("meta") or {}).get("count") or 0)
    articles: list[Article] = []
    for w in data.get("results") or []:
        art = _parse_work(w)
        if art:
            articles.append(art)
    return articles, total
