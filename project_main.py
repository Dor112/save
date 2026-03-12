# -*- coding: utf-8 -*-
"""
Точка входа для RSS https://cbr.ru/rss/project (проекты нормативных актов).
Загружает ленту, парсит и добавляет только новые записи в отдельный файл.
"""
from config import get_project_rss_url, get_project_output_file
from fetcher import fetch_with_playwright, save_last_response
from rss_parser import is_rss_content, parse_rss_to_entries, extract_rss_from_response
from storage import append_entries, get_existing_links


def main():
    rss_url = get_project_rss_url()
    output_file = get_project_output_file()
    print("Загрузка RSS (проекты):", rss_url)
    content = fetch_with_playwright(rss_url)
    if not content:
        print("Не удалось получить контент.")
        return

    content = extract_rss_from_response(content)

    if not is_rss_content(content):
        print("Ответ не похож на RSS (возможно, капча или ошибка).")
        save_last_response(content)
        return

    entries = parse_rss_to_entries(content)
    print(f"Распознано записей в ленте проектов: {len(entries)}")
    # Берём только последние 10 проектов.
    entries = entries[:10]
    print(f"Берём только последние {len(entries)} записей проектов.")
    existing_count = len(get_existing_links(output_file))
    added = append_entries(entries, output_file)
    print(
        f"Уже было в файле проектов: {existing_count}. "
        f"Добавлено новых: {added}. Результат: {output_file}"
    )


if __name__ == "__main__":
    main()

