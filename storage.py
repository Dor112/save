# -*- coding: utf-8 -*-
"""
Чтение и запись записей в файл. Поддержка только новых записей (без дубликатов по ссылке).
Формат: читаемые блоки с подписями Заголовок, Дата, Ссылка, Описание и (опционально) Текст.
"""
from pathlib import Path
from typing import List, Set

from article_fetcher import fetch_article_text

_LINK_PREFIX = "Ссылка: "


def _norm(s: str) -> str:
    """Одна строка, без переносов; NBSP и прочие спецпробелы заменяются на обычный пробел."""
    if not s:
        return ""
    t = s.replace("\n", " ").replace("\r", " ")
    t = t.replace("\u00a0", " ")  # неразрывный пробел (NBSP)
    t = t.replace("\u2007", " ").replace("\u202f", " ")  # цифровой пробел, узкий NBSP
    return t.strip()


def _clean_block(s: str) -> str:
    """Многострочный текст: нормализует спецпробелы и переводы строк."""
    if not s:
        return ""
    t = s.replace("\u00a0", " ").replace("\u2007", " ").replace("\u202f", " ")
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    return t.strip()


def get_existing_links(filepath: str) -> Set[str]:
    """Возвращает множество уже сохранённых ссылок (строки «Ссылка: ...» в файле)."""
    path = Path(filepath)
    if not path.exists():
        return set()
    links = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith(_LINK_PREFIX):
                link = line[len(_LINK_PREFIX):].strip()
                if link:
                    links.add(link)
    return links


def _format_entry(e: dict) -> str:
    """Один блок: Заголовок, Дата, Ссылка, Описание, опционально Текст статьи."""
    title = _norm(e.get("title", ""))
    date = _norm(e.get("date", ""))
    link = _norm(e.get("link", ""))
    desc = _norm(e.get("description", ""))
    body = _clean_block(e.get("body") or e.get("text") or e.get("content") or "")
    lines = [
        f"Заголовок: {title}",
        f"Дата: {date}",
        f"Ссылка: {link}",
        f"Описание: {desc}",
    ]
    if body:
        lines.append("Текст:")
        lines.append(body)
    lines.append("---")
    # Добавляем пустую строку после разделителя, чтобы визуально отделить статьи
    return "\n".join(lines) + "\n\n"


def append_entries(entries: List[dict], filepath: str) -> int:
    """
    Добавляет в файл только те записи, ссылки которых ещё не сохранены.
    Возвращает количество добавленных записей.
    """
    existing = get_existing_links(filepath)
    new_entries = [e for e in entries if _norm(e.get("link", "")) not in existing]
    if not new_entries:
        return 0
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for e in new_entries:
            # Если текста статьи ещё нет, попробуем его получить по ссылке.
            link = e.get("link") or ""
            # Для записей с флагом disable_pdf полный текст из PDF не тянем.
            if (
                link
                and not e.get("disable_pdf")
                and not e.get("body")
                and not e.get("text")
                and not e.get("content")
            ):
                article_text = fetch_article_text(link, pdf_source=e.get("pdf_source"))
                if article_text:
                    e = dict(e)
                    e["body"] = article_text
            f.write(_format_entry(e))
    return len(new_entries)


def write_entries_to_file(entries: List[dict], filepath: str) -> None:
    """Перезаписывает файл всеми записями в читаемом формате (Заголовок, Дата, Ссылка, Описание)."""
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(_format_entry(e))
