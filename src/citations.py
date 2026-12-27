"""Генератор библиографических ссылок: ГОСТ Р 7.0.5-2008, ГОСТ Р 7.0.100-2018, BibTeX, APA 7, IEEE, RIS."""
from __future__ import annotations

import datetime as _dt
import re
from typing import Tuple

from .models import Article

_CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def _is_cyrillic(text: str) -> bool:
    return bool(re.search(r"[А-Яа-яЁё]", text or ""))


def _translit(text: str) -> str:
    out = []
    for ch in text:
        low = ch.lower()
        if low in _CYR_TO_LAT:
            rep = _CYR_TO_LAT[low]
            out.append(rep.capitalize() if ch.isupper() else rep)
        elif ch.isascii() and ch.isalnum():
            out.append(ch)
    return "".join(out)


def _split_author(full_name: str) -> Tuple[str, list[str]]:
    """Splits an author name into (surname, [given_name_parts])."""
    name = re.sub(r"\s+", " ", (full_name or "").strip()).strip(",")
    if not name:
        return ("", [])
    if "," in name:
        # "Ivanov, Ivan Ivanovich" or "Smith, John A."
        parts = [p.strip() for p in name.split(",", 1)]
        surname = parts[0]
        given = [g for g in parts[1].replace(".", " ").split() if g]
        return (surname, given)
    tokens = name.split()
    if len(tokens) == 1:
        return (tokens[0], [])
    # If Russian pattern "Иванов И. И." or "Иванов Иван Иванович"
    if _is_cyrillic(name):
        # Check if first token is surname (most common when last token ends with '.' or length<=2)
        if len(tokens) >= 2 and (tokens[-1].endswith(".") or len(tokens[-1]) <= 2):
            surname = tokens[0]
            given = [t.strip(".") for t in tokens[1:] if t.strip(".")]
            return (surname, given)
        # "Иван Иванов" -> surname is last token (OpenAlex usually returns "First Last")
        surname = tokens[-1]
        given = [t.strip(".") for t in tokens[:-1] if t.strip(".")]
        return (surname, given)
    # English / Latin: OpenAlex/Crossref give "First Middle Last"
    surname = tokens[-1]
    given = [t.strip(".") for t in tokens[:-1] if t.strip(".")]
    return (surname, given)


def _initials(given: list[str], dot_space: str = ". ") -> str:
    inits = [g[0].upper() for g in given if g]
    if not inits:
        return ""
    return dot_space.join(inits) + "."


def _fmt_gost_author(full_name: str, surname_first: bool = True) -> str:
    surname, given = _split_author(full_name)
    if not surname:
        return ""
    inits = _initials(given, ". ")
    if surname_first:
        return f"{surname}, {inits}" if inits else surname
    return f"{inits} {surname}" if inits else surname


def _fmt_gost_author_plain(full_name: str) -> str:
    """ГОСТ Р 7.0.5-2008: 'Иванов И. И.' without comma in header."""
    surname, given = _split_author(full_name)
    if not surname:
        return ""
    inits = _initials(given, ". ")
    return f"{surname} {inits}" if inits else surname


def _today_ru() -> str:
    return _dt.date.today().strftime("%d.%m.%Y")


def _clean_pages(pages: str) -> str:
    p = (pages or "").strip()
    if not p:
        return ""
    return p.replace("--", "–").replace("-", "–")


def format_gost_2008(article: Article) -> str:
    """ГОСТ Р 7.0.5-2008 — библиографическая ссылка."""
    is_ru = _is_cyrillic(article.title) or (article.language or "").lower() == "ru"
    authors = [a for a in article.authors if a.strip()]
    title = (article.title or "Без названия").strip().rstrip(".")
    journal = (article.journal or "").strip()
    year = str(article.year) if article.year else "б. г."
    pages = _clean_pages(article.pages)
    vol = (article.volume or "").strip()
    issue = (article.issue or "").strip()

    t_label = "Т." if is_ru else "Vol."
    n_label = "№" if is_ru else "No."
    p_label = "С." if is_ru else "P."
    et_al = "и др." if is_ru else "et al."

    if len(authors) == 0:
        head = f"{title}"
    elif len(authors) <= 3:
        head = f"{', '.join(_fmt_gost_author_plain(a) for a in authors)} {title}"
    else:
        first_three = ", ".join(_fmt_gost_author_plain(a) for a in authors[:3])
        head = f"{title} / {first_three} [{et_al}]"

    parts = [head]
    if journal:
        parts[0] += f" // {journal}."
    else:
        parts[0] += "."

    parts.append(f"{year}.")
    if vol:
        parts.append(f"{t_label} {vol}.")
    if issue:
        parts.append(f"{n_label} {issue}.")
    if pages:
        parts.append(f"{p_label} {pages}.")

    doi_url = article.doi_url
    url = doi_url or (article.url or article.pdf_url or "").strip()
    if article.clean_doi:
        parts.append(f"DOI: {article.clean_doi}.")
    elif url:
        if is_ru:
            parts.append(f"URL: {url} (дата обращения: {_today_ru()}).")
        else:
            parts.append(f"URL: {url} (accessed: {_today_ru()}).")

    return " ".join(p.strip() for p in parts if p.strip())


def format_gost_2018(article: Article) -> str:
    """ГОСТ Р 7.0.100-2018 — библиографическая запись."""
    is_ru = _is_cyrillic(article.title) or (article.language or "").lower() == "ru"
    authors = [a for a in article.authors if a.strip()]
    title = (article.title or "Без названия").strip().rstrip(".")
    journal = (article.journal or "").strip()
    year = str(article.year) if article.year else "б. г."
    pages = _clean_pages(article.pages)
    vol = (article.volume or "").strip()
    issue = (article.issue or "").strip()

    t_label = "Т." if is_ru else "Vol."
    n_label = "№" if is_ru else "No."
    p_label = "С." if is_ru else "P."
    et_al = "и др." if is_ru else "et al."
    txt_label = "Текст : электронный" if is_ru else "Text : electronic"

    # Heading (1..3 authors: first author as heading; 4+: under title)
    if len(authors) == 1:
        a_hdr = _fmt_gost_author(authors[0], surname_first=True)
        a_resp = _fmt_gost_author(authors[0], surname_first=False)
        body = f"{a_hdr} {title} / {a_resp}"
    elif 2 <= len(authors) <= 3:
        a_hdr = _fmt_gost_author(authors[0], surname_first=True)
        a_resp = ", ".join(_fmt_gost_author(a, surname_first=False) for a in authors)
        body = f"{a_hdr} {title} / {a_resp}"
    elif len(authors) >= 4:
        a_resp = ", ".join(_fmt_gost_author(a, surname_first=False) for a in authors[:3])
        body = f"{title} / {a_resp} [{et_al}]"
    else:
        body = title

    if journal:
        body += f". — {txt_label}" if (article.clean_doi or article.url) else ""
        body += f" // {journal}."
    elif article.is_preprint:
        body += f" // arXiv preprint."
    else:
        body += "."

    tail = [f"— {year}."]
    if vol:
        tail.append(f"— {t_label} {vol}.")
    if issue:
        tail.append(f"— {n_label} {issue}.")
    if pages:
        tail.append(f"— {p_label} {pages}.")

    doi_url = article.doi_url
    if article.clean_doi:
        tail.append(f"— DOI {article.clean_doi}.")
    url = doi_url or (article.url or article.pdf_url or "").strip()
    if url:
        if is_ru:
            tail.append(f"— URL: {url} (дата обращения: {_today_ru()}).")
        else:
            tail.append(f"— URL: {url} (date of access: {_today_ru()}).")

    return f"{body} {' '.join(tail)}"


def format_apa7(article: Article) -> str:
    """APA 7th edition."""
    authors = [a for a in article.authors if a.strip()]
    fmt_authors = []
    for a in authors:
        surname, given = _split_author(a)
        inits = _initials(given, ". ")
        fmt_authors.append(f"{surname}, {inits}" if inits else surname)

    if len(fmt_authors) == 0:
        auth_str = ""
    elif len(fmt_authors) == 1:
        auth_str = fmt_authors[0]
    elif len(fmt_authors) <= 20:
        auth_str = ", ".join(fmt_authors[:-1]) + ", & " + fmt_authors[-1]
    else:
        auth_str = ", ".join(fmt_authors[:19]) + ", ... " + fmt_authors[-1]

    year = f"({article.year})." if article.year else "(n.d.)."
    title = (article.title or "Untitled").strip().rstrip(".") + "."

    parts = []
    if auth_str:
        parts.append(auth_str)
    parts.append(year)
    parts.append(title)

    journal = (article.journal or "").strip()
    if journal:
        j_part = journal
        if article.volume:
            j_part += f", {article.volume}"
            if article.issue:
                j_part += f"({article.issue})"
        elif article.issue:
            j_part += f", ({article.issue})"
        if article.pages:
            j_part += f", {_clean_pages(article.pages)}"
        parts.append(j_part + ".")

    if article.doi_url:
        parts.append(article.doi_url)
    elif article.url:
        parts.append(article.url)

    return " ".join(p for p in parts if p)


def format_ieee(article: Article) -> str:
    """IEEE citation style."""
    authors = [a for a in article.authors if a.strip()]
    fmt_authors = []
    for a in authors:
        surname, given = _split_author(a)
        inits = _initials(given, ". ")
        fmt_authors.append(f"{inits} {surname}".strip())

    if len(fmt_authors) == 0:
        auth_str = ""
    elif len(fmt_authors) == 1:
        auth_str = fmt_authors[0] + ", "
    elif len(fmt_authors) == 2:
        auth_str = f"{fmt_authors[0]} and {fmt_authors[1]}, "
    elif len(fmt_authors) <= 6:
        auth_str = ", ".join(fmt_authors[:-1]) + ", and " + fmt_authors[-1] + ", "
    else:
        auth_str = f"{fmt_authors[0]} et al., "

    title = (article.title or "Untitled").strip().rstrip(".")
    out = f'{auth_str}"{title},"'

    details = []
    if article.journal:
        details.append(article.journal.strip())
    if article.volume:
        details.append(f"vol. {article.volume}")
    if article.issue:
        details.append(f"no. {article.issue}")
    if article.pages:
        details.append(f"pp. {_clean_pages(article.pages)}")
    if article.year:
        details.append(str(article.year))

    if details:
        out += " " + ", ".join(details) + "."
    else:
        out += "."

    if article.clean_doi:
        out += f" doi: {article.clean_doi}."
    elif article.url:
        out += f" [Online]. Available: {article.url}."

    return out


def make_bibtex_key(article: Article) -> str:
    surname = "ref"
    if article.authors:
        s, _ = _split_author(article.authors[0])
        surname = _translit(s).lower() or "ref"
    year = str(article.year) if article.year else "nd"
    word = ""
    for w in re.findall(r"[\w]+", article.title or ""):
        if len(w) >= 4:
            word = _translit(w).lower()
            break
    return f"{surname}{year}{word}"


def format_bibtex(article: Article) -> str:
    """BibTeX entry."""
    entry_type = "misc" if article.is_preprint else "article"
    key = make_bibtex_key(article)
    lines = [f"@{entry_type}{{{key},"]

    if article.title:
        lines.append(f"  title     = {{{article.title.strip()}}},")
    if article.authors:
        bib_authors = []
        for a in article.authors:
            surname, given = _split_author(a)
            if given:
                bib_authors.append(f"{surname}, {' '.join(given)}")
            elif surname:
                bib_authors.append(surname)
        lines.append(f"  author    = {{{' and '.join(bib_authors)}}},")
    if article.journal:
        field_name = "howpublished" if article.is_preprint else "journal"
        lines.append(f"  {field_name:<9} = {{{article.journal.strip()}}},")
    if article.year:
        lines.append(f"  year      = {{{article.year}}},")
    if article.volume:
        lines.append(f"  volume    = {{{article.volume}}},")
    if article.issue:
        lines.append(f"  number    = {{{article.issue}}},")
    if article.pages:
        lines.append(f"  pages     = {{{article.pages.replace('–', '--').replace('-', '--')}}},")
    if article.clean_doi:
        lines.append(f"  doi       = {{{article.clean_doi}}},")
    if article.issns:
        lines.append(f"  issn      = {{{article.issns[0]}}},")
    url = article.doi_url or article.url or article.pdf_url
    if url:
        lines.append(f"  url       = {{{url}}},")
    if article.whitelist_level in (1, 2, 3, 4):
        lines.append(f"  note      = {{Белый список РЦНИ, Уровень {article.whitelist_level}}},")

    lines.append("}")
    return "\n".join(lines)


def format_ris(article: Article) -> str:
    """RIS format for Zotero / Mendeley / EndNote."""
    lines = ["TY  - JOUR" if not article.is_preprint else "TY  - ELEC"]
    if article.title:
        lines.append(f"TI  - {article.title.strip()}")
    for a in article.authors:
        surname, given = _split_author(a)
        if surname:
            lines.append(f"AU  - {surname}, {' '.join(given)}".rstrip(", "))
    if article.journal:
        lines.append(f"JO  - {article.journal.strip()}")
        lines.append(f"T2  - {article.journal.strip()}")
    if article.year:
        lines.append(f"PY  - {article.year}")
    if article.volume:
        lines.append(f"VL  - {article.volume}")
    if article.issue:
        lines.append(f"IS  - {article.issue}")
    if article.pages:
        parts = re.split(r"[-–]+", article.pages, maxsplit=1)
        if parts[0].strip():
            lines.append(f"SP  - {parts[0].strip()}")
        if len(parts) > 1 and parts[1].strip():
            lines.append(f"EP  - {parts[1].strip()}")
    if article.clean_doi:
        lines.append(f"DO  - {article.clean_doi}")
    if article.issns:
        lines.append(f"SN  - {article.issns[0]}")
    url = article.doi_url or article.url or article.pdf_url
    if url:
        lines.append(f"UR  - {url}")
    if article.abstract:
        lines.append(f"AB  - {article.abstract.replace(chr(10), ' ').strip()}")
    if article.whitelist_level in (1, 2, 3, 4):
        lines.append(f"N1  - Белый список РЦНИ: Уровень {article.whitelist_level}")
    lines.append("ER  - ")
    return "\n".join(lines)


CITATION_STYLES = [
    ("gost_2018", "ГОСТ Р 7.0.100-2018", format_gost_2018),
    ("gost_2008", "ГОСТ Р 7.0.5-2008", format_gost_2008),
    ("bibtex", "BibTeX", format_bibtex),
    ("apa7", "APA 7th", format_apa7),
    ("ieee", "IEEE", format_ieee),
]


def format_citation(article: Article, style_id: str) -> str:
    for sid, _, fn in CITATION_STYLES:
        if sid == style_id:
            return fn(article)
    return format_gost_2018(article)
