# -*- coding: utf-8 -*-
"""
Парсер HTML-страницы https://cbr.ru/analytics/na_vr/ (официальное опубликование
нормативных актов Банка России).

Извлекает номер, заголовок, дату официального опубликования (если удаётся)
и ссылку на PDF. Текст из PDF извлекается методом _extract_pdf_text_navr:
PyMuPDF (blocks) → PyMuPDF (rawdict) → pdfminer → OCR → pypdf.
"""
import re
from typing import List, Dict
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString


BASE_URL = "https://cbr.ru"


def _absolute_url(href: str) -> str:
    return urljoin(BASE_URL, href)


def parse_navr_page(html: str) -> List[Dict[str, str]]:
    """
    Парсит страницу официального опубликования нормативных актов и возвращает
    список словарей: link, title, date, description, pdf_source.
    """
    soup = BeautifulSoup(html or "", "html.parser")
    items: List[Dict[str, str]] = []

    # Ищем ссылки на документы (PDF) по шаблону UniDbQuery/File
    link_re = re.compile(r"/Queries/UniDbQuery/File/", re.I)

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if not link_re.search(href):
            continue

        title = (a.get_text() or "").strip()
        if not title:
            continue

        # Номер акта: текст вида "№ 7237-У от 11.11.2025" перед ссылкой
        number = ""
        for prev in a.previous_elements:
            if isinstance(prev, NavigableString):
                text = (prev or "").strip()
                if text.startswith("№"):
                    cleaned = text.strip()
                    cleaned = re.sub(r"(\S)(от\s)", r"\1 \2", cleaned)
                    number = cleaned
                    break

        # Строка с регистрацией и датой официального опубликования
        info_text = ""
        for nxt in a.next_elements:
            if isinstance(nxt, NavigableString):
                t = (nxt or "").strip()
                if not t:
                    continue
                if t.startswith("№"):
                    break
                if "Регистрация в Минюсте России" in t or "Официально опубликовано" in t:
                    info_text = t
                    break

        if info_text:
            info_text = re.sub(r"(\d{4})(Официально опубликовано)", r"\1 \2", info_text)

        # Дата официального опубликования
        pub_date = ""
        m = re.search(r"Официально опубликовано\s+([0-9.]+)", info_text)
        if m:
            pub_date = m.group(1)

        description_parts = []
        if number:
            description_parts.append(number)
        if info_text:
            description_parts.append(info_text)
        description = " | ".join(description_parts)

        items.append(
            {
                "link": _absolute_url(href),
                "title": title,
                "date": pub_date,
                "description": description,
                # Используем специальный метод извлечения для PDF ЦБ РФ
                "pdf_source": "navr",
            }
        )

    return items