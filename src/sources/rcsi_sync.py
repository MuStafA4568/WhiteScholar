"""Клиент официального открытого API Белого списка РЦНИ (journalrank.rcsi.science)."""
from __future__ import annotations

from typing import Optional

import requests

from ..db import normalize_issn

BASE_URL = "https://journalrank.rcsi.science/api/record-sources/{issn}/level"


def fetch_rcsi_level(issn: str, timeout: int = 8) -> Optional[dict]:
    """
    Запрашивает официальный уровень журнала в Белом списке РЦНИ по ISSN.
    Возвращает словарь {'issn': ..., 'level': 1..4, 'raw': ...} или None если не найден.
    При сетевой ошибке выбрасывает исключение.
    """
    ni = normalize_issn(issn)
    if not ni:
        raise ValueError(f"Некорректный формат ISSN: {issn}")

    url = BASE_URL.format(issn=ni)
    resp = requests.get(url, headers={"User-Agent": "WhiteScholar/1.0"}, timeout=timeout)
    if resp.status_code in (400, 404):
        return None
    resp.raise_for_status()
    data = resp.json()

    level = 0
    if isinstance(data, dict):
        for key in ("level", "rcsi_level", "tier", "value", "current_level"):
            v = data.get(key)
            if isinstance(v, int) and 1 <= v <= 4:
                level = v
                break
            if isinstance(v, str) and v.strip().isdigit() and 1 <= int(v.strip()) <= 4:
                level = int(v.strip())
                break
        if level == 0 and isinstance(data.get("data"), dict):
            v = data["data"].get("level")
            if isinstance(v, int) and 1 <= v <= 4:
                level = v
    elif isinstance(data, int) and 1 <= data <= 4:
        level = data

    return {"issn": ni, "level": level, "raw": data}
