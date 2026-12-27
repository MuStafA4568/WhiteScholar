"""Единый поисковый движок: параллельный опрос источников, дедупликация, сверка с Белым списком."""
from __future__ import annotations

import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from .db import Database, normalize_title
from .models import Article, SearchFilters, SearchResult
from .sources.arxiv_client import search_arxiv
from .sources.crossref import search_crossref
from .sources.doaj import search_doaj
from .sources.openalex import search_openalex
from .sources.semanticscholar import search_semantic_scholar


def _has_cyrillic(text: str) -> bool:
    return bool(re.search(r"[А-Яа-яЁё]", text or ""))


def _make_cache_key(filters: SearchFilters) -> str:
    payload = {
        "q": filters.query.strip().lower(),
        "lang": filters.lang_mode,
        "strict": filters.strict_whitelist,
        "levels": sorted(filters.levels),
        "y1": filters.year_from,
        "y2": filters.year_to,
        "oa": filters.oa_only,
        "np": filters.hide_preprints,
        "sort": filters.sort_by,
        "src": sorted(filters.sources),
        "jf": filters.journal_filter.strip().lower(),
        "pp": filters.per_page,
        "p": filters.page,
    }
    return hashlib.sha1(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _dedupe_articles(articles: list[Article]) -> list[Article]:
    seen_doi: dict[str, int] = {}
    seen_title: dict[str, int] = {}
    result: list[Article] = []

    for art in articles:
        doi = art.clean_doi.lower()
        tnorm = normalize_title(art.title)
        tkey = f"{tnorm}|{art.year or ''}" if tnorm else ""

        dup_idx = None
        if doi and doi in seen_doi:
            dup_idx = seen_doi[doi]
        elif tkey and tkey in seen_title:
            dup_idx = seen_title[tkey]

        if dup_idx is not None:
            existing = result[dup_idx]
            # Merge richer metadata into existing item
            if not existing.abstract and art.abstract:
                existing.abstract = art.abstract
            if not existing.pdf_url and art.pdf_url:
                existing.pdf_url = art.pdf_url
            if not existing.issns and art.issns:
                existing.issns = art.issns
            if not existing.journal and art.journal:
                existing.journal = art.journal
            if art.cited_by_count > existing.cited_by_count:
                existing.cited_by_count = art.cited_by_count
            if art.is_oa:
                existing.is_oa = True
            if not existing.volume and art.volume:
                existing.volume = art.volume
            if not existing.issue and art.issue:
                existing.issue = art.issue
            if not existing.pages and art.pages:
                existing.pages = art.pages
            continue

        idx = len(result)
        result.append(art)
        if doi:
            seen_doi[doi] = idx
        if tkey:
            seen_title[tkey] = idx

    return result


class SearchEngine:
    def __init__(self, db: Database) -> None:
        self.db = db

    def match_whitelist(self, articles: list[Article]) -> int:
        matched = 0
        for art in articles:
            j = self.db.lookup_journal(art.issns, art.journal)
            if j and j.is_whitelisted:
                art.whitelist_info = j
                art.whitelist_level = j.level
                matched += 1
            elif j:
                art.whitelist_info = j
                art.whitelist_level = 0
            else:
                art.whitelist_info = None
                art.whitelist_level = 0
        return matched

    def search(self, filters: SearchFilters, use_cache: bool = True) -> SearchResult:
        t0 = time.perf_counter()
        query = (filters.query or "").strip()
        if not query:
            return SearchResult([], 0, 0, {}, ["Введите поисковый запрос."], 0)

        cache_key = _make_cache_key(filters)
        if use_cache:
            cached = self.db.cache_get(cache_key, ttl_seconds=1800)
            if cached:
                arts = [Article.from_dict(d) for d in cached.get("articles", [])]
                wl_cnt = self.match_whitelist(arts)
                if filters.strict_whitelist:
                    arts = [a for a in arts if a.whitelist_level in filters.levels]
                return SearchResult(
                    articles=arts,
                    total_found=int(cached.get("total_found") or len(arts)),
                    whitelisted_count=wl_cnt,
                    source_stats=cached.get("source_stats", {}),
                    warnings=cached.get("warnings", []),
                    elapsed_ms=int((time.perf_counter() - t0) * 1000),
                    from_cache=True,
                )

        tasks: list[tuple[str, Callable[[], tuple[list[Article], int]]]] = []
        enabled = set(filters.sources or ["openalex"])
        is_cyr = _has_cyrillic(query)
        s2_key = self.db.get_setting("s2_api_key", "")
        mailto = self.db.get_setting("contact_email", "")

        if "openalex" in enabled:
            if filters.strict_whitelist and filters.levels:
                # Targeted whitelist ISSN queries (Russian + top international!)
                ru_issns = self.db.get_issns_for_levels(filters.levels, ru_only=True, limit=70)
                if filters.lang_mode in ("ru", "ru_en") and ru_issns:
                    tasks.append((
                        "OpenAlex (РФ БС)",
                        lambda issns=ru_issns: search_openalex(
                            filters,
                            language_override="ru" if filters.lang_mode == "ru" else None,
                            issn_subset=issns,
                            per_page_override=40,
                        ),
                    ))
                if filters.lang_mode in ("en", "ru_en", "all"):
                    all_issns = self.db.get_issns_for_levels(filters.levels, ru_only=False, limit=70)
                    if all_issns:
                        tasks.append((
                            "OpenAlex (БС)",
                            lambda issns=all_issns: search_openalex(
                                filters,
                                language_override="en" if filters.lang_mode == "en" else None,
                                issn_subset=issns,
                                per_page_override=40,
                            ),
                        ))
            else:
                if filters.lang_mode == "ru_en" and is_cyr:
                    # Run Russian-prioritized OpenAlex + general OpenAlex
                    tasks.append((
                        "OpenAlex (RU)",
                        lambda: search_openalex(filters, language_override="ru", per_page_override=35),
                    ))
                    tasks.append((
                        "OpenAlex",
                        lambda: search_openalex(filters, language_override=None, per_page_override=20),
                    ))
                else:
                    tasks.append((
                        "OpenAlex",
                        lambda: search_openalex(filters, per_page_override=40),
                    ))

        if "doaj" in enabled:
            tasks.append(("DOAJ", lambda: search_doaj(filters, page_size=15)))

        if "arxiv" in enabled and not filters.hide_preprints and not filters.strict_whitelist:
            tasks.append(("arXiv", lambda: search_arxiv(filters, max_results=10)))

        if "crossref" in enabled:
            tasks.append(("Crossref", lambda: search_crossref(filters, rows=15, mailto=mailto)))

        if "semanticscholar" in enabled:
            tasks.append((
                "Semantic Scholar",
                lambda: search_semantic_scholar(filters, limit=15, api_key=s2_key),
            ))

        all_articles: list[Article] = []
        total_found = 0
        source_stats: dict[str, str] = {}
        warnings: list[str] = []

        if tasks:
            with ThreadPoolExecutor(max_workers=min(len(tasks), 5)) as pool:
                future_map = {pool.submit(fn): label for label, fn in tasks}
                for fut in as_completed(future_map):
                    label = future_map[fut]
                    try:
                        arts, total = fut.result()
                        all_articles.extend(arts)
                        total_found = max(total_found, total)
                        source_stats[label] = f"{len(arts)}"
                    except Exception as exc:
                        source_stats[label] = "ошибка"
                        warnings.append(f"{label}: {exc}")

        # Deduplicate & match whitelist
        articles = _dedupe_articles(all_articles)
        self.match_whitelist(articles)

        # Journal text filter (non-ISSN)
        jf = (filters.journal_filter or "").strip().lower()
        if jf and not re.match(r"^[0-9]{4}-?[0-9]{3}[0-9Xx]$", jf):
            articles = [
                a for a in articles
                if jf in (a.journal or "").lower() or any(jf in i.lower() for i in a.issns)
            ]

        # Post-filter OA / preprints / year
        if filters.oa_only:
            articles = [a for a in articles if a.is_oa or a.pdf_url]
        if filters.hide_preprints:
            articles = [a for a in articles if not a.is_preprint]
        if filters.year_from:
            articles = [a for a in articles if a.year is None or a.year >= filters.year_from]
        if filters.year_to:
            articles = [a for a in articles if a.year is None or a.year <= filters.year_to]

        wl_count = sum(1 for a in articles if a.whitelist_level in (1, 2, 3, 4))

        if filters.strict_whitelist:
            allowed = set(filters.levels or [1, 2, 3, 4])
            articles = [a for a in articles if a.whitelist_level in allowed]
        elif filters.levels and len(filters.levels) < 4:
            allowed = set(filters.levels)
            articles = [a for a in articles if a.whitelist_level == 0 or a.whitelist_level in allowed]

        # Smart sorting
        def _lang_bonus(a: Article) -> int:
            if filters.lang_mode == "ru_en" and is_cyr:
                return 0 if (_has_cyrillic(a.title) or a.language == "ru") else 1
            return 0

        if filters.sort_by == "citations":
            articles.sort(key=lambda a: (-(a.cited_by_count), a.whitelist_level or 9))
        elif filters.sort_by == "year":
            articles.sort(key=lambda a: (-(a.year or 0), -(a.cited_by_count)))
        elif filters.sort_by == "whitelist":
            articles.sort(key=lambda a: (a.whitelist_level if a.whitelist_level else 9, _lang_bonus(a), -(a.cited_by_count)))
        else:
            # Relevance: boost whitelisted articles & Cyrillic when query is Russian
            articles.sort(key=lambda a: (
                0 if a.whitelist_level in (1, 2) else (1 if a.whitelist_level in (3, 4) else 2),
                _lang_bonus(a),
                -(min(a.cited_by_count, 5000)),
            ))

        elapsed = int((time.perf_counter() - t0) * 1000)

        if articles and not warnings:
            self.db.cache_set(
                cache_key,
                {
                    "articles": [a.to_dict() for a in articles],
                    "total_found": total_found,
                    "source_stats": source_stats,
                    "warnings": warnings,
                },
            )

        self.db.add_history(
            query,
            {"lang": filters.lang_mode, "strict": filters.strict_whitelist, "levels": filters.levels},
            len(articles),
        )

        return SearchResult(
            articles=articles,
            total_found=max(total_found, len(articles)),
            whitelisted_count=wl_count,
            source_stats=source_stats,
            warnings=warnings,
            elapsed_ms=elapsed,
            from_cache=False,
        )
