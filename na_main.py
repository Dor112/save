# -*- coding: utf-8 -*-
"""
Точка входа для страницы https://cbr.ru/na/ (правовые акты).
Загружает HTML, парсит и добавляет только новые записи (по ссылке) в отдельный файл.
"""
from config import get_na_url, get_na_output_file
from fetcher import fetch_with_playwright, save_last_response
from na_parser import parse_na_page
from storage import append_entries, get_existing_links


def main():
    url = get_na_url()
    output_file = get_na_output_file()
    print("Загрузка страницы правовых актов:", url)
    content = fetch_with_playwright(url)
    if not content:
        print("Не удалось получить контент.")
        return

    # Здесь ожидается HTML-страница, поэтому просто сохраняем при ошибке
    entries = parse_na_page(content)
    if not entries:
        print("Не удалось распознать записи на странице. HTML сохранён для отладки.")
        save_last_response(content)
        return

    print(f"Распознано правовых актов на странице: {len(entries)}")
    # Ограничиваемся последними 10 правовыми актами.
    entries = entries[:10]
    print(f"Берём только последние {len(entries)} правовых актов.")
    existing_count = len(get_existing_links(output_file))
    added = append_entries(entries, output_file)
    print(
        f"Уже было в файле правовых актов: {existing_count}. "
        f"Добавлено новых: {added}. Результат: {output_file}"
    )


if __name__ == "__main__":
    main()

