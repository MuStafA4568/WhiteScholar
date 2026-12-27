from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class JournalInfo:
    id: Optional[int] = None
    title: str = ""
    issn_l: str = ""
    issns: list[str] = field(default_factory=list)
    level: int = 0  # 1..4 for White List, 0 = unknown/not in list
    state: str = "active"  # active | discontinued
    country: str = ""
    publisher: str = ""
    subject: str = ""
    rsci: bool = False
    vak: bool = False
    scopus: bool = False
    wos: bool = False
    homepage: str = ""
    works_count: int = 0
    cited_by_count: int = 0
    source: str = "manual"  # seed_openalex | rcsi_import | rcsi_api | manual
    notes: str = ""

    @property
    def is_whitelisted(self) -> bool:
        return self.level in (1, 2, 3, 4) and self.state != "discontinued"

    @property
    def level_label(self) -> str:
        if self.state == "discontinued":
            return f"Исключён (был Ур. {self.level})" if self.level else "Исключён"
        if self.level in (1, 2, 3, 4):
            return f"Уровень {self.level}"
        return "Не в списке"

    @property
    def badges_text(self) -> list[str]:
        tags = []
        if self.rsci:
            tags.append("RSCI")
        if self.vak:
            tags.append("ВАК")
        if self.scopus:
            tags.append("Scopus")
        if self.wos:
            tags.append("WoS")
        return tags


@dataclass
class Article:
    uid: str
    title: str
    authors: list[str] = field(default_factory=list)
    year: Optional[int] = None
    journal: str = ""
    issns: list[str] = field(default_factory=list)
    volume: str = ""
    issue: str = ""
    pages: str = ""
    doi: str = ""
    url: str = ""
    pdf_url: str = ""
    abstract: str = ""
    cited_by_count: int = 0
    is_oa: bool = False
    is_preprint: bool = False
    language: str = ""
    source_api: str = ""  # openalex | doaj | arxiv | crossref | semanticscholar
    work_type: str = "article"  # article | preprint | conference | book | review
    publisher: str = ""

    # Filled after whitelist matching
    whitelist_level: int = 0  # 0 = not found, 1..4 = level
    whitelist_info: Optional[JournalInfo] = None

    @property
    def is_whitelisted(self) -> bool:
        return (
            self.whitelist_level in (1, 2, 3, 4)
            and (self.whitelist_info is None or self.whitelist_info.state != "discontinued")
        )

    @property
    def doi_url(self) -> str:
        d = (self.doi or "").strip()
        if not d:
            return ""
        d = d.replace("https://doi.org/", "").replace("http://doi.org/", "").replace("doi:", "").strip()
        return f"https://doi.org/{d}" if d else ""

    @property
    def clean_doi(self) -> str:
        d = (self.doi or "").strip()
        for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/", "doi:", "DOI:"):
            if d.startswith(prefix):
                d = d[len(prefix):].strip()
        return d

    def to_dict(self) -> dict:
        return {
            "uid": self.uid,
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "journal": self.journal,
            "issns": self.issns,
            "volume": self.volume,
            "issue": self.issue,
            "pages": self.pages,
            "doi": self.clean_doi,
            "url": self.url,
            "pdf_url": self.pdf_url,
            "abstract": self.abstract,
            "cited_by_count": self.cited_by_count,
            "is_oa": self.is_oa,
            "is_preprint": self.is_preprint,
            "language": self.language,
            "source_api": self.source_api,
            "work_type": self.work_type,
            "publisher": self.publisher,
            "whitelist_level": self.whitelist_level,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Article":
        return cls(
            uid=data.get("uid", ""),
            title=data.get("title", ""),
            authors=list(data.get("authors") or []),
            year=data.get("year"),
            journal=data.get("journal", ""),
            issns=list(data.get("issns") or []),
            volume=str(data.get("volume") or ""),
            issue=str(data.get("issue") or ""),
            pages=str(data.get("pages") or ""),
            doi=data.get("doi", ""),
            url=data.get("url", ""),
            pdf_url=data.get("pdf_url", ""),
            abstract=data.get("abstract", ""),
            cited_by_count=int(data.get("cited_by_count") or 0),
            is_oa=bool(data.get("is_oa")),
            is_preprint=bool(data.get("is_preprint")),
            language=data.get("language", ""),
            source_api=data.get("source_api", ""),
            work_type=data.get("work_type", "article"),
            publisher=data.get("publisher", ""),
            whitelist_level=int(data.get("whitelist_level") or 0),
        )


@dataclass
class SearchFilters:
    query: str
    lang_mode: str = "ru_en"  # ru_en | ru | en | all
    strict_whitelist: bool = False
    levels: list[int] = field(default_factory=lambda: [1, 2, 3, 4])
    year_from: Optional[int] = None
    year_to: Optional[int] = None
    oa_only: bool = False
    hide_preprints: bool = False
    sort_by: str = "relevance"  # relevance | citations | year | whitelist
    sources: list[str] = field(default_factory=lambda: ["openalex", "doaj", "arxiv"])
    journal_filter: str = ""
    per_page: int = 25
    page: int = 1


@dataclass
class SearchResult:
    articles: list[Article]
    total_found: int
    whitelisted_count: int
    source_stats: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    elapsed_ms: int = 0
    from_cache: bool = False
