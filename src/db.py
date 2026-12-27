"""SQLite-хранилище: Белый список РЦНИ, импорт CSV/JSON/XLSX, избранное, история и кэш."""
from __future__ import annotations

import csv
import datetime as _dt
import json
import os
import re
import sqlite3
import threading
import time
from typing import Any, Optional

from .models import Article, JournalInfo
from .paths import resource_path, user_data_dir

DATA_DIR = user_data_dir()
DEFAULT_DB_PATH = os.path.join(DATA_DIR, "whitescholar.db")
SEED_JSON_PATH = resource_path("data", "seed_whitelist.json")

_ISSN_RE = re.compile(r"^[0-9]{4}-?[0-9]{3}[0-9Xx]$")


def normalize_issn(raw: Any) -> str:
    if not raw:
        return ""
    s = re.sub(r"[^0-9Xx]", "", str(raw)).upper()
    if len(s) == 8:
        return f"{s[:4]}-{s[4:]}"
    return ""


def extract_issns(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        items = raw
    else:
        items = re.split(r"[,;\s/|]+", str(raw))
    out: list[str] = []
    for item in items:
        ni = normalize_issn(item)
        if ni and ni not in out:
            out.append(ni)
    return out


def normalize_title(title: str) -> str:
    if not title:
        return ""
    t = title.lower().replace("ё", "е")
    t = re.sub(r"[^a-zа-я0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _parse_level(raw: Any) -> int:
    if raw is None:
        return 0
    if isinstance(raw, int):
        return raw if 1 <= raw <= 4 else 0
    s = str(raw).strip().lower()
    if not s:
        return 0
    m = re.search(r"([1-4])", s)
    return int(m.group(1)) if m else 0


def _parse_bool(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return raw != 0
    s = str(raw or "").strip().lower()
    return s in ("1", "true", "yes", "да", "+", "y", "включен", "включён", "active")


class Database:
    def __init__(self, db_path: str = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        self._ensure_seeded()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS journals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    title_norm TEXT NOT NULL,
                    issn_l TEXT,
                    level INTEGER NOT NULL DEFAULT 0,
                    state TEXT NOT NULL DEFAULT 'active',
                    country TEXT DEFAULT '',
                    publisher TEXT DEFAULT '',
                    subject TEXT DEFAULT '',
                    rsci INTEGER DEFAULT 0,
                    vak INTEGER DEFAULT 0,
                    scopus INTEGER DEFAULT 0,
                    wos INTEGER DEFAULT 0,
                    homepage TEXT DEFAULT '',
                    works_count INTEGER DEFAULT 0,
                    cited_by_count INTEGER DEFAULT 0,
                    source TEXT DEFAULT 'manual',
                    notes TEXT DEFAULT '',
                    updated_at TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS journal_issns (
                    issn TEXT PRIMARY KEY,
                    journal_id INTEGER NOT NULL,
                    FOREIGN KEY (journal_id) REFERENCES journals(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_journals_title_norm ON journals(title_norm);
                CREATE INDEX IF NOT EXISTS idx_journals_level ON journals(level);

                CREATE TABLE IF NOT EXISTS bookmarks (
                    uid TEXT PRIMARY KEY,
                    article_json TEXT NOT NULL,
                    folder TEXT DEFAULT 'Общая подборка',
                    note TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS search_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT NOT NULL,
                    filters_json TEXT DEFAULT '{}',
                    results_count INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS search_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_ts REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def _ensure_seeded(self) -> None:
        with self._lock:
            cnt = self._conn.execute("SELECT COUNT(*) FROM journals").fetchone()[0]
        if cnt == 0 and os.path.exists(SEED_JSON_PATH):
            try:
                self.import_json_file(SEED_JSON_PATH, default_source="seed_openalex")
            except Exception:
                pass

    # --- Settings ---
    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self._conn.commit()

    # --- Whitelist CRUD & Lookup ---
    def _row_to_journal(self, row: sqlite3.Row, issns: Optional[list[str]] = None) -> JournalInfo:
        if issns is None:
            with self._lock:
                irows = self._conn.execute(
                    "SELECT issn FROM journal_issns WHERE journal_id = ?", (row["id"],)
                ).fetchall()
                issns = [r[0] for r in irows]
        return JournalInfo(
            id=row["id"],
            title=row["title"],
            issn_l=row["issn_l"] or (issns[0] if issns else ""),
            issns=issns,
            level=row["level"],
            state=row["state"],
            country=row["country"] or "",
            publisher=row["publisher"] or "",
            subject=row["subject"] or "",
            rsci=bool(row["rsci"]),
            vak=bool(row["vak"]),
            scopus=bool(row["scopus"]),
            wos=bool(row["wos"]),
            homepage=row["homepage"] or "",
            works_count=row["works_count"] or 0,
            cited_by_count=row["cited_by_count"] or 0,
            source=row["source"] or "manual",
            notes=row["notes"] or "",
        )

    def upsert_journal(self, info: JournalInfo) -> int:
        all_issns: list[str] = []
        for raw in ([info.issn_l] if info.issn_l else []) + list(info.issns or []):
            ni = normalize_issn(raw)
            if ni and ni not in all_issns:
                all_issns.append(ni)

        title = (info.title or "").strip()
        tnorm = normalize_title(title)
        now = _dt.datetime.now().isoformat(timespec="seconds")

        with self._lock:
            existing_id: Optional[int] = None
            if info.id:
                existing_id = info.id
            else:
                for issn in all_issns:
                    r = self._conn.execute(
                        "SELECT journal_id FROM journal_issns WHERE issn = ?", (issn,)
                    ).fetchone()
                    if r:
                        existing_id = r[0]
                        break
                if existing_id is None and tnorm:
                    r = self._conn.execute(
                        "SELECT id FROM journals WHERE title_norm = ?", (tnorm,)
                    ).fetchone()
                    if r:
                        existing_id = r[0]

            if existing_id is not None:
                self._conn.execute(
                    """
                    UPDATE journals SET
                        title = ?, title_norm = ?, issn_l = ?, level = ?, state = ?,
                        country = ?, publisher = ?, subject = ?, rsci = ?, vak = ?,
                        scopus = ?, wos = ?, homepage = ?, works_count = ?, cited_by_count = ?,
                        source = ?, notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        title, tnorm, (all_issns[0] if all_issns else ""), info.level, info.state,
                        info.country, info.publisher, info.subject, int(info.rsci), int(info.vak),
                        int(info.scopus), int(info.wos), info.homepage, info.works_count,
                        info.cited_by_count, info.source, info.notes, now, existing_id,
                    ),
                )
                jid = existing_id
            else:
                cur = self._conn.execute(
                    """
                    INSERT INTO journals (
                        title, title_norm, issn_l, level, state,
                        country, publisher, subject, rsci, vak,
                        scopus, wos, homepage, works_count, cited_by_count,
                        source, notes, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        title, tnorm, (all_issns[0] if all_issns else ""), info.level, info.state,
                        info.country, info.publisher, info.subject, int(info.rsci), int(info.vak),
                        int(info.scopus), int(info.wos), info.homepage, info.works_count,
                        info.cited_by_count, info.source, info.notes, now,
                    ),
                )
                jid = int(cur.lastrowid)

            for issn in all_issns:
                self._conn.execute(
                    "INSERT INTO journal_issns (issn, journal_id) VALUES (?, ?) "
                    "ON CONFLICT(issn) DO UPDATE SET journal_id = excluded.journal_id",
                    (issn, jid),
                )
            self._conn.commit()
            return jid

    def delete_journal(self, journal_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM journal_issns WHERE journal_id = ?", (journal_id,))
            self._conn.execute("DELETE FROM journals WHERE id = ?", (journal_id,))
            self._conn.commit()

    def clear_journals_by_source(self, source: Optional[str] = None) -> None:
        with self._lock:
            if source:
                self._conn.execute(
                    "DELETE FROM journal_issns WHERE journal_id IN (SELECT id FROM journals WHERE source = ?)",
                    (source,),
                )
                self._conn.execute("DELETE FROM journals WHERE source = ?", (source,))
            else:
                self._conn.execute("DELETE FROM journal_issns")
                self._conn.execute("DELETE FROM journals")
            self._conn.commit()

    def lookup_journal(self, issns: list[str], title: str = "") -> Optional[JournalInfo]:
        with self._lock:
            for raw in issns or []:
                ni = normalize_issn(raw)
                if not ni:
                    continue
                row = self._conn.execute(
                    """
                    SELECT j.* FROM journals j
                    JOIN journal_issns ji ON ji.journal_id = j.id
                    WHERE ji.issn = ?
                    LIMIT 1
                    """,
                    (ni,),
                ).fetchone()
                if row:
                    return self._row_to_journal(row)

            tnorm = normalize_title(title)
            if tnorm and len(tnorm) >= 5:
                row = self._conn.execute(
                    "SELECT * FROM journals WHERE title_norm = ? LIMIT 1", (tnorm,)
                ).fetchone()
                if row:
                    return self._row_to_journal(row)
        return None

    def get_issns_for_levels(self, levels: list[int], ru_only: bool = False, limit: int = 80) -> list[str]:
        if not levels:
            return []
        placeholders = ",".join("?" for _ in levels)
        sql = f"""
            SELECT j.issn_l FROM journals j
            WHERE j.state = 'active' AND j.level IN ({placeholders}) AND j.issn_l != ''
        """
        params: list[Any] = list(levels)
        if ru_only:
            sql += " AND UPPER(j.country) = 'RU'"
        sql += " ORDER BY j.level ASC, j.cited_by_count DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [r[0] for r in rows if r[0]]

    def list_journals(
        self, query: str = "", level: Optional[int] = None, country: str = "", limit: int = 500
    ) -> list[JournalInfo]:
        sql = "SELECT * FROM journals WHERE 1=1"
        params: list[Any] = []
        if level in (1, 2, 3, 4):
            sql += " AND level = ?"
            params.append(level)
        if country:
            sql += " AND UPPER(country) = ?"
            params.append(country.upper())
        q = (query or "").strip()
        if q:
            ni = normalize_issn(q)
            if ni:
                sql += (
                    " AND (issn_l = ? OR id IN (SELECT journal_id FROM journal_issns WHERE issn = ?))"
                )
                params.extend([ni, ni])
            else:
                qnorm = f"%{normalize_title(q)}%"
                qlike = f"%{q}%"
                sql += " AND (title_norm LIKE ? OR title LIKE ? OR publisher LIKE ? OR issn_l LIKE ?)"
                params.extend([qnorm, qlike, qlike, qlike])
        sql += " ORDER BY CASE WHEN level BETWEEN 1 AND 4 THEN level ELSE 9 END, cited_by_count DESC, title ASC LIMIT ?"
        params.append(limit)

        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            if not rows:
                return []
            ids = [r["id"] for r in rows]
            ph = ",".join("?" for _ in ids)
            imap: dict[int, list[str]] = {i: [] for i in ids}
            for ir in self._conn.execute(
                f"SELECT journal_id, issn FROM journal_issns WHERE journal_id IN ({ph})", ids
            ).fetchall():
                imap[ir[0]].append(ir[1])
            return [self._row_to_journal(r, imap.get(r["id"], [])) for r in rows]

    def get_whitelist_stats(self) -> dict[str, Any]:
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM journals").fetchone()[0]
            by_level = {}
            for r in self._conn.execute(
                "SELECT level, COUNT(*) FROM journals WHERE state = 'active' GROUP BY level"
            ).fetchall():
                by_level[int(r[0])] = int(r[1])
            ru = self._conn.execute(
                "SELECT COUNT(*) FROM journals WHERE UPPER(country) = 'RU'"
            ).fetchone()[0]
            issns = self._conn.execute("SELECT COUNT(*) FROM journal_issns").fetchone()[0]
            sources = {}
            for r in self._conn.execute(
                "SELECT source, COUNT(*) FROM journals GROUP BY source"
            ).fetchall():
                sources[str(r[0])] = int(r[1])
        return {
            "total": total,
            "by_level": by_level,
            "ru": ru,
            "intl": total - ru,
            "issns": issns,
            "sources": sources,
        }

    # --- Importers (JSON / CSV / XLSX, supporting official RCSI schema!) ---
    def _record_to_journal(self, rec: dict[str, Any], default_source: str = "rcsi_import") -> Optional[JournalInfo]:
        # Case-insensitive key access
        low: dict[str, Any] = {str(k).strip().lower(): v for k, v in rec.items() if k is not None}

        def pick(*keys: str) -> Any:
            for k in keys:
                if k in low and low[k] not in (None, ""):
                    return low[k]
            return None

        title = str(
            pick(
                "title", "full_title", "name", "journal", "journal_title",
                "название", "наименование", "полное название", "журнал", "display_name",
            )
            or ""
        ).strip()

        issns: list[str] = []
        for k in (
            "issn_l", "issn", "issns", "eissn", "e_issn", "pissn", "p_issn",
            "print_issn", "online_issn", "electronic_issn", "issn_print", "issn_online",
            "issn_e", "issn_p", "печатный issn", "электронный issn",
        ):
            val = low.get(k)
            if val:
                for ni in extract_issns(val):
                    if ni not in issns:
                        issns.append(ni)

        if not title and issns:
            title = f"Journal ({issns[0]})"
        if not title or not issns:
            return None

        raw_lvl = pick(
            "level", "rcsi_level", "whitelist_level", "wl_level", "tier",
            "уровень", "уровень бс", "уровень рцни", "уровень егпни", "категория",
        )
        level = _parse_level(raw_lvl)

        raw_state = str(pick("state", "status", "статус") or "active").strip().lower()
        state = "discontinued" if any(
            w in raw_state for w in ("discontinu", "exclud", "исключ", "неактив", "inactive", "closed")
        ) else "active"
        if pick("date_discontinued", "дата исключения") and state == "active":
            # Only treat discontinued if explicitly flagged or non-empty past date
            state = "discontinued"

        # Flags (RCSI often stores databases/index lists)
        dbs = str(pick("databases", "indexes", "базы", "индексация") or "").lower()
        rsci = _parse_bool(pick("rsci", "is_rsci")) or ("rsci" in dbs)
        vak = _parse_bool(pick("vak", "is_vak", "вак")) or ("vak" in dbs or "вак" in dbs)
        scopus = _parse_bool(pick("scopus", "is_scopus")) or ("scopus" in dbs)
        wos = _parse_bool(pick("wos", "web_of_science", "is_wos")) or ("wos" in dbs or "web of science" in dbs)

        country = str(pick("country", "country_code", "страна") or "").strip().upper()
        if country in ("РОССИЯ", "РОССИЙСКАЯ ФЕДЕРАЦИЯ", "RUSSIA", "RUS"):
            country = "RU"

        return JournalInfo(
            title=title,
            issn_l=issns[0],
            issns=issns,
            level=level,
            state=state,
            country=country[:8],
            publisher=str(pick("publisher", "host_organization_name", "издатель", "издательство") or "").strip(),
            subject=str(pick("subject", "subjects", "field", "discipline", "область", "тематика", "оэср") or "").strip(),
            rsci=rsci,
            vak=vak,
            scopus=scopus,
            wos=wos,
            homepage=str(pick("homepage", "url", "website", "сайт") or "").strip(),
            works_count=int(pick("works_count") or 0) if str(pick("works_count") or "0").isdigit() else 0,
            cited_by_count=int(pick("cited_by_count") or 0) if str(pick("cited_by_count") or "0").isdigit() else 0,
            source=str(pick("source") or default_source),
            notes=str(pick("notes", "notice", "примечание", "комментарий") or "").strip(),
        )

    def _bulk_upsert(self, journals: list[JournalInfo]) -> int:
        if not journals:
            return 0
        now = _dt.datetime.now().isoformat(timespec="seconds")
        count = 0
        with self._lock:
            # Build fast existing lookup caches
            issn_map = dict(self._conn.execute("SELECT issn, journal_id FROM journal_issns").fetchall())
            title_map = dict(self._conn.execute("SELECT title_norm, id FROM journals").fetchall())

            for info in journals:
                if not info.issns:
                    continue
                tnorm = normalize_title(info.title)
                existing_id = None
                for issn in info.issns:
                    if issn in issn_map:
                        existing_id = issn_map[issn]
                        break
                if existing_id is None and tnorm in title_map:
                    existing_id = title_map[tnorm]

                if existing_id is not None:
                    self._conn.execute(
                        """
                        UPDATE journals SET
                            title = ?, title_norm = ?, issn_l = ?, level = ?, state = ?,
                            country = COALESCE(NULLIF(?, ''), country),
                            publisher = COALESCE(NULLIF(?, ''), publisher),
                            subject = COALESCE(NULLIF(?, ''), subject),
                            rsci = ?, vak = ?, scopus = ?, wos = ?,
                            homepage = COALESCE(NULLIF(?, ''), homepage),
                            works_count = CASE WHEN ? > 0 THEN ? ELSE works_count END,
                            cited_by_count = CASE WHEN ? > 0 THEN ? ELSE cited_by_count END,
                            source = ?, notes = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            info.title, tnorm, info.issn_l, info.level, info.state,
                            info.country, info.publisher, info.subject,
                            int(info.rsci), int(info.vak), int(info.scopus), int(info.wos),
                            info.homepage, info.works_count, info.works_count,
                            info.cited_by_count, info.cited_by_count,
                            info.source, info.notes, now, existing_id,
                        ),
                    )
                    jid = existing_id
                else:
                    cur = self._conn.execute(
                        """
                        INSERT INTO journals (
                            title, title_norm, issn_l, level, state,
                            country, publisher, subject, rsci, vak,
                            scopus, wos, homepage, works_count, cited_by_count,
                            source, notes, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            info.title, tnorm, info.issn_l, info.level, info.state,
                            info.country, info.publisher, info.subject,
                            int(info.rsci), int(info.vak), int(info.scopus), int(info.wos),
                            info.homepage, info.works_count, info.cited_by_count,
                            info.source, info.notes, now,
                        ),
                    )
                    jid = int(cur.lastrowid)
                    if tnorm:
                        title_map[tnorm] = jid

                for issn in info.issns:
                    self._conn.execute(
                        "INSERT INTO journal_issns (issn, journal_id) VALUES (?, ?) "
                        "ON CONFLICT(issn) DO UPDATE SET journal_id = excluded.journal_id",
                        (issn, jid),
                    )
                    issn_map[issn] = jid
                count += 1

            self._conn.commit()
        return count

    def import_json_file(self, path: str, default_source: str = "rcsi_import") -> int:
        with open(path, "r", encoding="utf-8-sig") as f:
            payload = json.load(f)
        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict):
            rows = payload.get("journals") or payload.get("items") or payload.get("data") or payload.get("results") or []
        else:
            rows = []
        parsed = []
        for rec in rows:
            if isinstance(rec, dict):
                j = self._record_to_journal(rec, default_source=default_source)
                if j:
                    parsed.append(j)
        return self._bulk_upsert(parsed)

    def import_csv_file(self, path: str, default_source: str = "rcsi_import") -> int:
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1251", "latin-1"):
            try:
                with open(path, "r", encoding=enc) as f:
                    text = f.read()
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("Не удалось определить кодировку CSV-файла.")

        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
            delim = dialect.delimiter
        except Exception:
            delim = ";" if sample.count(";") > sample.count(",") else ","

        reader = csv.DictReader(text.splitlines(), delimiter=delim)
        parsed = []
        for row in reader:
            j = self._record_to_journal(row, default_source=default_source)
            if j:
                parsed.append(j)
        return self._bulk_upsert(parsed)

    def import_xlsx_file(self, path: str, default_source: str = "rcsi_import") -> int:
        import openpyxl

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(next(rows_iter))]
        except StopIteration:
            return 0
        parsed = []
        for row in rows_iter:
            rec = {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}
            j = self._record_to_journal(rec, default_source=default_source)
            if j:
                parsed.append(j)
        wb.close()
        return self._bulk_upsert(parsed)

    def import_file(self, path: str) -> int:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".json":
            return self.import_json_file(path)
        if ext in (".csv", ".tsv", ".txt"):
            return self.import_csv_file(path)
        if ext in (".xlsx", ".xlsm"):
            return self.import_xlsx_file(path)
        raise ValueError(f"Неподдерживаемый формат файла: {ext} (нужен .csv, .json или .xlsx)")

    # --- Bookmarks / Bibliography ---
    def save_bookmark(self, article: Article, folder: str = "Общая подборка", note: str = "") -> None:
        now = _dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO bookmarks (uid, article_json, folder, note, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET
                    article_json = excluded.article_json,
                    folder = excluded.folder,
                    note = excluded.note
                """,
                (article.uid, json.dumps(article.to_dict(), ensure_ascii=False), folder, note, now),
            )
            self._conn.commit()

    def remove_bookmark(self, uid: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM bookmarks WHERE uid = ?", (uid,))
            self._conn.commit()

    def is_bookmarked(self, uid: str) -> bool:
        with self._lock:
            r = self._conn.execute("SELECT 1 FROM bookmarks WHERE uid = ?", (uid,)).fetchone()
            return bool(r)

    def list_bookmark_uids(self) -> set[str]:
        with self._lock:
            return {r[0] for r in self._conn.execute("SELECT uid FROM bookmarks").fetchall()}

    def list_bookmarks(self) -> list[tuple[Article, str, str, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT article_json, folder, note, created_at FROM bookmarks ORDER BY created_at DESC"
            ).fetchall()
        out = []
        for r in rows:
            try:
                art = Article.from_dict(json.loads(r[0]))
                j = self.lookup_journal(art.issns, art.journal)
                if j:
                    art.whitelist_info = j
                    art.whitelist_level = j.level if j.state == "active" else 0
                out.append((art, r[1] or "Общая подборка", r[2] or "", r[3] or ""))
            except Exception:
                continue
        return out

    # --- Search History ---
    def add_history(self, query: str, filters_dict: dict, count: int) -> None:
        now = _dt.datetime.now().isoformat(timespec="seconds")
        with self._lock:
            self._conn.execute(
                "INSERT INTO search_history (query, filters_json, results_count, created_at) VALUES (?, ?, ?, ?)",
                (query.strip(), json.dumps(filters_dict, ensure_ascii=False), count, now),
            )
            # Keep last 50
            self._conn.execute(
                "DELETE FROM search_history WHERE id NOT IN (SELECT id FROM search_history ORDER BY id DESC LIMIT 50)"
            )
            self._conn.commit()

    def get_history(self, limit: int = 15) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT query FROM search_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [r[0] for r in rows if r[0]]

    # --- Cache ---
    def cache_get(self, key: str, ttl_seconds: int = 3600) -> Optional[dict]:
        with self._lock:
            r = self._conn.execute(
                "SELECT payload_json, created_ts FROM search_cache WHERE cache_key = ?", (key,)
            ).fetchone()
            if not r:
                return None
            if time.time() - r[1] > ttl_seconds:
                self._conn.execute("DELETE FROM search_cache WHERE cache_key = ?", (key,))
                self._conn.commit()
                return None
            try:
                return json.loads(r[0])
            except Exception:
                return None

    def cache_set(self, key: str, payload: dict) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO search_cache (cache_key, payload_json, created_ts)
                VALUES (?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    created_ts = excluded.created_ts
                """,
                (key, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            # Trim old cache
            self._conn.execute(
                "DELETE FROM search_cache WHERE cache_key NOT IN (SELECT cache_key FROM search_cache ORDER BY created_ts DESC LIMIT 120)"
            )
            self._conn.commit()
