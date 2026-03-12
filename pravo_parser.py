# -*- coding: utf-8 -*-
"""
Парсер Официального портала правовой информации (publication.pravo.gov.ru).

6 разделов:
  1. Президент РФ        — /documents/block/president
  2. Правительство РФ    — /documents/block/government
  3. Банк России         — /documents/block/foiv715
  4. ФАС России          — /documents/block/foiv305
  5. Роскомнадзор        — /documents/block/foiv291
  6. Роспотребнадзор     — /documents/block/foiv315

Структура страницы (подтверждена анализом HTML):
  Каждый документ — блок с:
    <a href="/document/0001202603080006">Заголовок</a>
    Дата опубликования: DD.MM.YYYY
    <a href="/file/pdf?eoNumber=0001202603080006">PDF</a>

PDF — сканы документов (изображения), текст извлекается через Tesseract OCR.
"""

import re
import time
from typing import List, Dict, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

BASE_URL = "http://publication.pravo.gov.ru"

# Задержка между запросами
_CRAWL_DELAY = 1.0

# Максимум документов за один проход
_MAX_DOCS = 10

# Разделы портала
SECTIONS = {
    "pravo_president":    "/documents/block/president",
    "pravo_government":   "/documents/block/government",
    "pravo_cbr":          "/documents/block/foiv715",
    "pravo_fas":          "/documents/block/foiv305",
    "pravo_rkn":          "/documents/block/foiv291",
    "pravo_rospotreb":    "/documents/block/foiv315",
}

# Выходные файлы
OUTPUT_FILES = {
    "pravo_president":    "pravo_president_entries.txt",
    "pravo_government":   "pravo_government_entries.txt",
    "pravo_cbr":          "pravo_cbr_entries.txt",
    "pravo_fas":          "pravo_fas_entries.txt",
    "pravo_rkn":          "pravo_rkn_entries.txt",
    "pravo_rospotreb":    "pravo_rospotreb_entries.txt",
}


def _abs(href: str) -> str:
    if href.startswith("http"):
        return href
    return urljoin(BASE_URL, href)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _extract_date(text: str) -> str:
    m = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", text or "")
    return m.group(1) if m else ""


# ---------------------------------------------------------------------------
# Уровень 1: список документов со страницы раздела
# ---------------------------------------------------------------------------

def extract_doc_links(html: str) -> List[Dict[str, str]]:
    """
    Парсит страницу раздела pravo.gov.ru.

    Реальная вёрстка (подтверждена HTML):
      <div class="documents-table-row">
        <a href="/document/XXXX" class="documents-item-name">Заголовок</a>
        <span class="info-name">Номер опубликования: </span>
        <span class="info-data">XXXX</span>
        <span class="info-name">Дата опубликования: </span>
        <span class="info-data">DD.MM.YYYY</span>
        <a href="/file/pdf?eoNumber=XXXX" class="documents-item-file">PDF</a>
      </div>
    """
    soup = BeautifulSoup(html or "", "html.parser")
    results: List[Dict[str, str]] = []
    seen: set = set()

    for row in soup.select("div.documents-table-row"):
        # Заголовок и ссылка на карточку документа
        name_a = row.select_one("a.documents-item-name")
        if not name_a:
            continue

        href = name_a.get("href", "")
        if not href:
            continue

        full_url = _abs(href)
        if full_url in seen:
            continue
        seen.add(full_url)

        title = _clean(name_a.get_text())
        if not title:
            continue

        # Номер опубликования и дата — из span.info-data
        info_spans = row.select("span.info-data")
        eo_number = ""
        date = ""
        if len(info_spans) >= 1:
            eo_number = _clean(info_spans[0].get_text())
        if len(info_spans) >= 2:
            date = _clean(info_spans[1].get_text())

        # Если номер не нашли — берём из href
        if not eo_number:
            eo_number = href.split("/document/")[-1].strip()

        # Прямая ссылка на PDF
        pdf_a = row.select_one("a.documents-item-file")
        if pdf_a:
            pdf_url = _abs(pdf_a.get("href", ""))
        else:
            pdf_url = _abs(f"/file/pdf?eoNumber={eo_number}")

        results.append({
            "url": full_url,
            "title": title,
            "date": date,
            "eo_number": eo_number,
            "pdf_url": pdf_url,
        })

    return results


# ---------------------------------------------------------------------------
# Уровень 2: OCR PDF-скана
# ---------------------------------------------------------------------------

def _ocr_pdf_scan(data: bytes, ocr_fn) -> str:
    """
    Извлекает текст из PDF-скана через переданную OCR-функцию.
    ocr_fn принимает bytes PDF и возвращает str.
    """
    if not data or not data.startswith(b"%PDF"):
        return ""
    try:
        return ocr_fn(data)
    except Exception as e:
        print(f"    OCR ошибка: {e}")
        return ""


# ---------------------------------------------------------------------------
# Главная функция: обход раздела
# ---------------------------------------------------------------------------

def crawl_pravo_section(
    section_html: str,
    source_tag: str,
    fetch_fn,
    ocr_fn,
    max_docs: int = _MAX_DOCS,
) -> List[Dict[str, str]]:
    """
    1) Из section_html берёт список ссылок на документы
    2) Для каждого документа скачивает PDF и применяет OCR

    Параметры:
      section_html  — HTML страницы раздела
      source_tag    — метка источника (pravo_president и т.п.)
      fetch_fn      — функция загрузки URL → bytes (для PDF)
      ocr_fn        — функция OCR: bytes → str
      max_docs      — максимум документов за проход
    """
    docs = extract_doc_links(section_html)
    print(f"  Найдено документов: {len(docs)}")

    if not docs:
        return []

    entries: List[Dict[str, str]] = []

    for i, doc in enumerate(docs[:max_docs]):
        print(f"  [{i+1}/{min(len(docs), max_docs)}] {doc['title'][:60]}")
        print(f"    PDF: {doc['pdf_url']}")

        # Скачиваем PDF
        try:
            pdf_data = fetch_fn(doc["pdf_url"])
        except Exception as e:
            print(f"    Ошибка скачивания PDF: {e}")
            pdf_data = b""

        # OCR
        body = ""
        if pdf_data:
            body = _ocr_pdf_scan(pdf_data, ocr_fn)
            if body:
                print(f"    ✓ OCR: {len(body)} символов")
            else:
                print(f"    ✗ OCR не дал результата")

        entries.append({
            "link": doc["url"],
            "title": doc["title"],
            "date": doc["date"],
            "description": f"Номер опубликования: {doc['eo_number']}",
            "body": body,
            "source": source_tag,
            "disable_pdf": True,
        })

        time.sleep(_CRAWL_DELAY)

    return entries