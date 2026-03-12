# -*- coding: utf-8 -*-
"""
Точка входа: страница официального опубликования нормативных актов ЦБ РФ
https://cbr.ru/analytics/na_vr/. Парсит страницу, проверяет новые акты и
добавляет их в файл.
"""
from config import get_rss_url, get_output_file
from fetcher import fetch_with_playwright, save_last_response
from navr_parser import parse_navr_page
from storage import append_entries, get_existing_links


def main():
    page_url = get_rss_url()
    output_file = get_output_file()
    print("Загрузка страницы официального опубликования:", page_url)
    content = fetch_with_playwright(page_url)
    if not content:
        print("Не удалось получить контент.")
        return

    entries = parse_navr_page(content)
    if not entries:
        print("Не удалось распознать акты на странице. HTML сохранён для отладки.")
        save_last_response(content)
        return

    print(f"Распознано актов на странице: {len(entries)}")
    # Ограничиваемся последними 10 актами, чтобы не обрабатывать слишком много статей за раз.
    entries = entries[:10]
    print(f"Берём только последние {len(entries)} актов.")
    existing_count = len(get_existing_links(output_file))
    added = append_entries(entries, output_file)
    print(f"Уже было в файле: {existing_count}. Добавлено новых: {added}. Результат: {output_file}")


if __name__ == "__main__":
    main()
