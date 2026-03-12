# -*- coding: utf-8 -*-
"""
Логика запуска парсинга каждого из трёх разделов ФНС.
Импортируется из fns_main.py и run_all.py.
"""
from fetcher import fetch_with_playwright, save_last_response
from article_fetcher import fetch_article_text
from fns_parser import parse_fns_letters, parse_fns_normativ, parse_fns_docs
from storage import append_entries, get_existing_links

# URL трёх разделов ФНС
FNS_LETTERS_URL  = "https://www.nalog.gov.ru/rn77/about_fts/about_nalog/"
FNS_NORMATIV_URL = "https://www.nalog.gov.ru/rn77/about_fts/docs_fts/"
FNS_DOCS_URL     = "https://www.nalog.gov.ru/rn77/about_fts/docs/"

# Выходные файлы
FNS_LETTERS_FILE  = "fns_letters_entries.txt"
FNS_NORMATIV_FILE = "fns_normativ_entries.txt"
FNS_DOCS_FILE     = "fns_docs_entries.txt"

# Количество документов за один проход
_LIMIT = 10


def _fetch_article(url: str) -> str:
    """Обёртка fetch_article_text с нужными параметрами для ФНС."""
    return fetch_article_text(url, pdf_source="fns")


def _run(url: str, output_file: str, parser_fn, label: str) -> None:
    print(f"Загрузка страницы раздела: {url}")
    section_html = fetch_with_playwright(url)
    if not section_html:
        print("Не удалось получить HTML раздела.")
        return

    print(f"Обход документов раздела [{label}]...")
    entries = parser_fn(
        section_html,
        fetch_fn=fetch_with_playwright,
        fetch_article_fn=_fetch_article,
        max_docs=_LIMIT,
    )

    if not entries:
        print(f"Документы не найдены [{label}]. HTML сохранён для отладки.")
        save_last_response(section_html)
        return

    print(f"Получено документов: {len(entries)}")
    existing_count = len(get_existing_links(output_file))

    # Не вызываем повторно fetch_article_text в storage — текст уже есть в "body"
    added = append_entries(entries, output_file)
    print(f"Уже было: {existing_count}. Добавлено новых: {added}. Файл: {output_file}")


def run_fns_letters():
    _run(FNS_LETTERS_URL, FNS_LETTERS_FILE, parse_fns_letters, "fns_letters")


def run_fns_normativ():
    _run(FNS_NORMATIV_URL, FNS_NORMATIV_FILE, parse_fns_normativ, "fns_normativ")


def run_fns_docs():
    _run(FNS_DOCS_URL, FNS_DOCS_FILE, parse_fns_docs, "fns_docs")