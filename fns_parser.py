# -*- coding: utf-8 -*-
"""
Парсер трёх разделов ФНС России с получением текста каждого документа.

Реальная вёрстка nalog.gov.ru (подтверждена анализом HTML):
  Список документов — div.news-block__item > div.news-block__text > a[href]
    Ссылка содержит:
      - текст вида «Письмо от 02 марта 2026 № БС-36-21/1558@»
      - вложенный <p> с заголовком документа
    Числовой ID в URL: /rn77/about_fts/docs/16606641/

  Карточка документа — загружается отдельно, текст в основном контентном блоке.

Двухуровневый краулер:
  1) extract_doc_links  — собирает ссылки и метаданные из списка
  2) crawl_fns_section  — заходит на каждую карточку, забирает текст
"""

import re
import time
from typing import List, Dict, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

BASE_URL = "https://www.nalog.gov.ru"
_CRAWL_DELAY = 1.5  # секунды между запросами карточек


def _abs(href: str) -> str:
    if href.startswith("http"):
        return href
    return urljoin(BASE_URL, href)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


# ---------------------------------------------------------------------------
# Парсинг даты из русскоязычного текста вида «от 02 марта 2026»
# ---------------------------------------------------------------------------

_RU_MONTHS = {
    "января": "01", "февраля": "02", "марта": "03", "апреля": "04",
    "мая": "05", "июня": "06", "июля": "07", "августа": "08",
    "сентября": "09", "октября": "10", "ноября": "11", "декабря": "12",
}


def _extract_date(text: str) -> str:
    """
    Извлекает дату из строки.
    Форматы: «от 02 марта 2026», «02.03.2026», «2026-03-02».
    """
    # «от DD месяц YYYY»
    m = re.search(
        r"от\s+(\d{1,2})\s+(января|февраля|марта|апреля|мая|июня|июля|"
        r"августа|сентября|октября|ноября|декабря)\s+(\d{4})",
        text, re.I
    )
    if m:
        day = m.group(1).zfill(2)
        mon = _RU_MONTHS[m.group(2).lower()]
        year = m.group(3)
        return f"{day}.{mon}.{year}"

    # DD.MM.YYYY
    m = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", text)
    if m:
        return m.group(1)

    return ""


# ---------------------------------------------------------------------------
# Уровень 1: список документов со страницы раздела
# ---------------------------------------------------------------------------

def extract_doc_links(html: str) -> List[Dict[str, str]]:
    """
    Парсит страницу раздела ФНС и возвращает список документов.
    Каждый элемент: {url, title, date, doc_type, description}

    Вёрстка: div.news-block__item > div.news-block__text > a[href="/rn77/.../XXXXXXX/"]
    Ссылка содержит строку «ТипДокумента от DD месяц YYYY № XXXX» и <p> с заголовком.
    """
    soup = BeautifulSoup(html or "", "html.parser")
    results: List[Dict[str, str]] = []
    seen: set = set()

    for item in soup.select("div.news-block__item"):
        a = item.select_one("div.news-block__text > a[href]")
        if not a:
            # Fallback: любая ссылка внутри блока
            a = item.find("a", href=True)
        if not a:
            continue

        href = a.get("href", "")
        # Должен быть числовой ID в конце: /rn77/about_fts/docs/16606641/
        if not re.search(r"/\d{5,}/?$", href):
            continue

        full_url = _abs(href)
        if full_url in seen:
            continue
        seen.add(full_url)

        # Текст ссылки содержит «Тип от DD месяц YYYY № XXX»
        # <p> внутри ссылки — заголовок документа
        a_text_node = _clean(a.find(string=True, recursive=False) or "")
        p_tag = a.find("p")
        description = _clean(p_tag.get_text()) if p_tag else ""

        # Убираем кавычки-ёлочки из описания
        description = description.strip("«»\"' ")

        # Тип документа (первое слово до «от»)
        doc_type = ""
        m = re.match(r"^([А-Яа-яЁё\s\-]+?)\s+от\s", a_text_node, re.I)
        if m:
            doc_type = _clean(m.group(1))

        # Номер документа
        doc_num = ""
        m = re.search(r"№\s*([\w\-/@]+)", a_text_node)
        if m:
            doc_num = m.group(1).strip()

        # Дата
        date = _extract_date(a_text_node)

        # Финальный заголовок
        if description:
            title = description
        elif a_text_node:
            title = a_text_node
        else:
            title = _clean(a.get_text())

        # Тег типа документа из div.tags__item (кроме скрытых)
        if not doc_type:
            for tag_div in item.select("div.tags__item"):
                if tag_div.get("style") and "display: none" in tag_div.get("style", ""):
                    continue
                t = _clean(tag_div.get_text())
                if t and t != "Утратил актуальность":
                    doc_type = t
                    break

        # Пометка «утратил актуальность»
        outdated = any(
            "утратил актуальность" in _clean(d.get_text()).lower()
            for d in item.select("div.tags__item")
            if not (d.get("style") and "display: none" in d.get("style", ""))
        )

        result_desc_parts = []
        if doc_type and doc_num:
            result_desc_parts.append(f"{doc_type} № {doc_num}")
        elif doc_type:
            result_desc_parts.append(doc_type)
        elif doc_num:
            result_desc_parts.append(f"№ {doc_num}")
        if outdated:
            result_desc_parts.append("Утратил актуальность")

        results.append({
            "url": full_url,
            "title": title,
            "date": date,
            "description": " | ".join(result_desc_parts),
            "doc_type": doc_type,
        })

    return results


# ---------------------------------------------------------------------------
# Уровень 2: текст карточки документа
# ---------------------------------------------------------------------------

# Блоки, которые удаляем перед извлечением текста
_NOISE_SELECTORS = [
    "header", "footer", "nav", "aside",
    "div.header", "div.footer", "div.breadcrumb",
    "div.sidebar", "div.menu", "div.banner",
    "div.top-panel", "div.region-select",
    "div.tags", "div.social", "div.search",
    "div.pagination", "div.news-block__related",
    "script", "style", "noscript",
]

# Основной контентный блок карточки
_CONTENT_SELECTORS = [
    "div.document-body",
    "div.doc-content",
    "div.document-content",
    "div.content-document",
    "div.main-text",
    "div.article-body",
    "div.content-area",
    "div#documentContent",
    "div.document__body",
    "div.content",
    "div#content",
    "main",
]


def _parse_text_block(html: str) -> Dict[str, str]:
    """
    Парсит блок(и) div.text_block — основной контент карточки ФНС.

    Поддерживает два формата вёрстки:

    Формат 1 — Письма (about_nalog, docs):
      <strong>Номер: </strong>СД-36-2/355@
      <strong>Вопрос: </strong>Текст вопроса
      <strong>Ответ: </strong>
      <div><p>Текст...</p></div>
      <div class="download">...</div>

    Формат 2 — Проекты приказов / нормативные акты (docs_fts, docs):
      <p class="gray">Дата публикации: 03.03.2026</p>
      <p class="bigger2">Заголовок документа</p>
      <div>
        <strong>Дата документа:</strong> 03.03.2026
        <strong>Вид документа:</strong> Проект приказа
      </div>
      <div style="padding-top: 5px">
        <p>Основной текст...</p>
      </div>
      + отдельный div.text_block с div.download (несколько файлов)

    Возвращает словарь:
      number, date_letter, date_pub, doc_type, title,
      question, answer, body_text, file_urls (через \n)
    """
    soup = BeautifulSoup(html or "", "html.parser")
    result: Dict[str, str] = {
        "number": "", "date_letter": "", "date_pub": "",
        "doc_type": "", "title": "",
        "question": "", "answer": "", "body_text": "",
        "file_urls": "",
    }

    # Собираем все div.text_block на странице
    blocks = soup.select("div.text_block")
    if not blocks:
        return result

    # --- Ссылки на файлы из ВСЕХ блоков (включая отдельный блок "Прикрепленные документы") ---
    file_urls: List[str] = []
    seen_file_urls: set = set()
    for block in blocks:
        for a in block.find_all("a", href=True):
            href = a["href"]
            if re.search(r"\.(pdf|doc|docx|rtf)(\?.*)?$", href, re.I):
                full = _abs(href)
                if full not in seen_file_urls:
                    seen_file_urls.add(full)
                    file_urls.append(full)
    result["file_urls"] = "\n".join(file_urls)

    # Основной блок — первый div.text_block
    block = blocks[0]

    # Удаляем блоки с файлами перед парсингом текста — не нужны в теле
    for dl in block.select("div.download"):
        dl.decompose()

    # -----------------------------------------------------------------------
    # Формат 2: p.bigger2 — заголовок, p.gray — дата публикации
    # -----------------------------------------------------------------------
    title_tag = block.select_one("p.bigger2")
    if title_tag:
        result["title"] = _clean(title_tag.get_text())

    gray_tag = block.select_one("p.gray")
    if gray_tag:
        date_pub = _extract_date(_clean(gray_tag.get_text()))
        if date_pub:
            result["date_pub"] = date_pub

    # Метаданные из <span> и <strong> (Формат 2)
    for el in block.find_all(["span", "strong"]):
        # Пропускаем скрытые элементы
        style = el.get("style", "")
        if "display: none" in style or "display:none" in style:
            continue
        label = _clean(el.get_text()).rstrip(":").strip()
        value_node = el.next_sibling
        value = _clean(str(value_node)).strip() if value_node and hasattr(value_node, "strip") else ""
        if not value:
            continue
        label_lower = label.lower()
        if "дата документа" in label_lower or "дата письма" in label_lower:
            result["date_letter"] = value
        elif "дата публикации" in label_lower and not result["date_pub"]:
            result["date_pub"] = _extract_date(value) or value
        elif "вид документа" in label_lower or "вид акта" in label_lower:
            result["doc_type"] = value
        elif "номер" in label_lower:
            result["number"] = value
        elif "вопрос" in label_lower:
            result["question"] = value

    # Основной текст (Формат 2): div с padding-top, содержащий <p>
    body_parts: List[str] = []
    for div in block.find_all("div", style=True):
        style = div.get("style", "")
        if "display: none" in style or "display:none" in style:
            continue
        if "padding-top" in style:
            t = _clean(div.get_text(separator="\n"))
            if t and len(t) > 20:
                body_parts.append(t)
    if body_parts:
        result["body_text"] = "\n\n".join(body_parts)

    # -----------------------------------------------------------------------
    # Формат 1: <strong>Ответ:</strong> + следующие siblings
    # -----------------------------------------------------------------------
    answer_strong = None
    for strong in block.find_all("strong"):
        if "ответ" in _clean(strong.get_text()).lower():
            answer_strong = strong
            break

    if answer_strong:
        answer_parts = []
        for sib in answer_strong.next_siblings:
            if hasattr(sib, "get") and sib.get("class") and "download" in sib.get("class", []):
                break
            if hasattr(sib, "select"):
                for dl in sib.select("div.download"):
                    dl.decompose()
                t = _clean(sib.get_text(separator="\n"))
                if t:
                    answer_parts.append(t)
            elif hasattr(sib, "strip"):
                t = _clean(str(sib))
                if t:
                    answer_parts.append(t)
        result["answer"] = "\n".join(answer_parts).strip()

    return result


def _format_card_body(parsed: Dict[str, str], files_text: Dict[str, str]) -> str:
    """
    Собирает итоговый текст записи из распарсенных полей.

    files_text: {url: текст_файла} — тексты скачанных приложений.

    Формат вывода:
      [Вопрос: ...]        — если есть (Формат 1)
      [Ответ: ...]         — если есть (Формат 1)
      [Текст: ...]         — если есть (Формат 2)
      [Приложение "Имя":] — для каждого файла
      [текст файла]
    """
    parts = []

    # Формат 1: вопрос + ответ
    if parsed.get("question"):
        parts.append(f"Вопрос: {parsed['question']}")
    if parsed.get("answer"):
        parts.append(f"Ответ:\n{parsed['answer']}")

    # Формат 2: основной текст документа
    if parsed.get("body_text") and not parsed.get("answer"):
        parts.append(f"Текст:\n{parsed['body_text']}")

    # Приложения
    for url, text in files_text.items():
        if text:
            # Берём имя файла как подпись
            fname = url.rstrip("/").split("/")[-1]
            parts.append(f"Приложение ({fname}):\n{text}")

    return "\n\n".join(parts).strip()


def _extract_card_fallback(html: str) -> str:
    """
    Запасной вариант — если div.text_block не найден,
    берём текст из стандартных контентных блоков.
    """
    soup = BeautifulSoup(html or "", "html.parser")
    for sel in _NOISE_SELECTORS:
        for tag in soup.select(sel):
            tag.decompose()
    for sel in _CONTENT_SELECTORS:
        el = soup.select_one(sel)
        if el:
            text = el.get_text(separator="\n", strip=True)
            if len(text) > 150:
                return _cleanup_text(text)
    body = soup.body or soup
    return _cleanup_text(body.get_text(separator="\n", strip=True))


def _cleanup_text(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)
    counts: Dict[str, int] = {}
    result = []
    for line in lines:
        if len(line) < 50:
            counts[line] = counts.get(line, 0) + 1
            if counts[line] > 2:
                continue
        result.append(line)
    return "\n".join(result).strip()


# ---------------------------------------------------------------------------
# Главная функция: двухуровневый обход
# ---------------------------------------------------------------------------

def crawl_fns_section(
    section_html: str,
    source_tag: str,
    fetch_fn,
    fetch_article_fn,
    max_docs: int = 10,
) -> List[Dict[str, str]]:
    """
    1) Из section_html берёт список ссылок на документы
    2) Для каждой карточки:
       - парсит div.text_block: метаданные, Вопрос, Ответ
       - если есть файл (DOCX/PDF) — скачивает и добавляет как Приложение
       - итоговый body = Вопрос + Ответ + Приложение
    """
    doc_links = extract_doc_links(section_html)
    print(f"  Найдено ссылок на документы: {len(doc_links)}")

    if not doc_links:
        return []

    entries: List[Dict[str, str]] = []

    for i, doc in enumerate(doc_links[:max_docs]):
        card_url = doc["url"]
        print(f"  [{i+1}/{min(len(doc_links), max_docs)}] {card_url}")

        try:
            card_html = fetch_fn(card_url)
        except Exception as e:
            print(f"    Ошибка загрузки: {e}")
            card_html = ""

        body = ""
        date = doc["date"]

        if card_html:
            parsed = _parse_text_block(card_html)

            # Уточняем дату из карточки если в списке не было
            if not date and parsed.get("date_letter"):
                date = parsed["date_letter"]
            if not date and parsed.get("date_pub"):
                date = parsed["date_pub"]

            # Скачиваем ВСЕ файлы-приложения
            files_text: Dict[str, str] = {}
            for file_url in (parsed.get("file_urls") or "").splitlines():
                file_url = file_url.strip()
                if not file_url:
                    continue
                print(f"    Файл: {file_url}")
                try:
                    text = fetch_article_fn(file_url)
                    if text:
                        files_text[file_url] = text
                except Exception as e:
                    print(f"    Ошибка скачивания файла: {e}")

            # Собираем body
            if parsed.get("question") or parsed.get("answer") or parsed.get("body_text") or files_text:
                body = _format_card_body(parsed, files_text)
            else:
                body = _extract_card_fallback(card_html)

        entries.append({
            "link": card_url,
            "title": doc["title"],
            "date": date,
            "description": doc["description"],
            "body": body,
            "source": source_tag,
            "disable_pdf": True,  # текст уже получен, storage не качает повторно
        })

        time.sleep(_CRAWL_DELAY)

    return entries


# ---------------------------------------------------------------------------
# Публичные функции для трёх разделов
# ---------------------------------------------------------------------------

def parse_fns_letters(section_html: str, fetch_fn, fetch_article_fn,
                      max_docs: int = 10) -> List[Dict[str, str]]:
    """Письма ФНС, обязательные для применения налоговыми органами."""
    return crawl_fns_section(section_html, "fns_letters", fetch_fn, fetch_article_fn, max_docs)


def parse_fns_normativ(section_html: str, fetch_fn, fetch_article_fn,
                       max_docs: int = 10) -> List[Dict[str, str]]:
    """Нормативные правовые акты ФНС."""
    return crawl_fns_section(section_html, "fns_normativ", fetch_fn, fetch_article_fn, max_docs)


def parse_fns_docs(section_html: str, fetch_fn, fetch_article_fn,
                   max_docs: int = 10) -> List[Dict[str, str]]:
    """Документы ФНС."""
    return crawl_fns_section(section_html, "fns_docs", fetch_fn, fetch_article_fn, max_docs)