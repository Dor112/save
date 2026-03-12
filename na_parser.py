# -*- coding: utf-8 -*-
"""
Парсер HTML-страницы https://cbr.ru/na/ (правовые акты).
Извлекает номер, заголовок, тип документа и ссылку.
"""
import re
from typing import List, Dict
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString


BASE_URL = "https://cbr.ru"


def _absolute_url(href: str) -> str:
    return urljoin(BASE_URL, href)


def parse_na_page(html: str) -> List[Dict[str, str]]:
    """
    Парсит страницу правовых актов и возвращает список словарей:
    number, title, type, link, description.
    """
    soup = BeautifulSoup(html or "", "html.parser")
    items: List[Dict[str, str]] = []

    # Ищем только ссылки на сами документы (файлы и карточки актов)
    link_re = re.compile(r"/(Crosscut|StaticHtml)/LawActs/File/", re.I)

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not link_re.search(href):
            continue
        title = (a.get_text() or "").strip()
        if not title:
            continue

        # Ищем номер документа "№ ..."
        number = ""
        for prev in a.previous_elements:
            if isinstance(prev, NavigableString):
                text = (prev or "").strip()
                if text.startswith("№ "):
                    number = text[2:].strip()
                    break

        # Ищем тип документа (Информационное письмо, Указание Банка России и т.п.)
        doc_type = ""
        for nxt in a.next_elements:
            if isinstance(nxt, NavigableString):
                t = (nxt or "").strip()
                if not t:
                    continue
                if t.startswith("№ "):
                    # Начался следующий блок
                    break
                # Отфильтруем технические строки
                if "Загрузить еще" in t or "Архив" in t:
                    continue
                doc_type = t
                break

        description_parts = []
        if number:
            description_parts.append(f"№ {number}")
        if doc_type:
            description_parts.append(doc_type)
        description = " | ".join(description_parts)

        items.append(
            {
                "link": _absolute_url(href),
                "title": title,
                "date": "",
                "description": description,
            }
        )

    return items

