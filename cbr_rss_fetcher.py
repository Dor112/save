# -*- coding: utf-8 -*-
"""
Парсер RSS-ленты ЦБ РФ (нормативные акты).
Сохраняет в текстовый файл: ссылка, дата, краткое описание.
При появлении капчи обходит через 2captcha.
Использует Playwright и BeautifulSoup4.
"""
import os
import re
from pathlib import Path
from typing import List, Optional

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

RSS_URL = "https://cbr.ru/rss/navr"
OUTPUT_FILE = "cbr_navr_entries.txt"
# Ключ 2captcha: задайте переменную окружения CAPTCHA_API_KEY или TWOCAPTCHA_API_KEY
CAPTCHA_API_KEY_ENV = "CAPTCHA_API_KEY"
CAPTCHA_API_KEY_ALT_ENV = "TWOCAPTCHA_API_KEY"


def get_captcha_api_key():
    return os.environ.get(CAPTCHA_API_KEY_ENV) or os.environ.get(CAPTCHA_API_KEY_ALT_ENV)


def is_rss_content(html: str) -> bool:
    """Проверяет, что контент — это RSS (XML), а не HTML с капчей."""
    text = (html or "").strip()
    return text.startswith("<?xml") or text.startswith("<rss") or "<rss " in text[:500]


def has_recaptcha(html: str) -> bool:
    """Проверяет наличие reCAPTCHA на странице."""
    return bool(
        re.search(r"g-recaptcha|data-sitekey|grecaptcha\.execute|g-recaptcha-response", html, re.I)
    )


def get_sitekey(html: str) -> Optional[str]:
    """Извлекает data-sitekey reCAPTCHA из HTML."""
    m = re.search(r'data-sitekey\s*=\s*["\']([^"\']+)["\']', html, re.I)
    return m.group(1) if m else None


def parse_rss_to_entries(xml_content: str) -> List[dict]:
    """Парсит RSS XML и возвращает список словарей с link, date, description."""
    soup = BeautifulSoup(xml_content, "xml")
    entries = []
    for item in soup.find_all("item"):
        link = (item.find("link") or item.find("guid"))
        link = (link.get_text().strip() if link else "").strip()
        if not link and item.find("guid"):
            link = item.find("guid").get_text().strip()
        pub = item.find("pubDate")
        date = pub.get_text().strip() if pub else ""
        desc = item.find("description")
        description = (desc.get_text().strip() if desc else "").strip()
        title = item.find("title")
        title_text = (title.get_text().strip() if title else "").strip()
        if not description and title_text:
            description = title_text
        entries.append({"link": link, "date": date, "description": description})
    return entries


def solve_captcha_and_refresh(page, page_url: str, html: str) -> Optional[str]:
    """
    Решает reCAPTCHA через 2captcha, подставляет токен в страницу и возвращает новый HTML.
    """
    api_key = get_captcha_api_key()
    if not api_key:
        print("Переменная окружения CAPTCHA_API_KEY (или TWOCAPTCHA_API_KEY) не задана. Капчу обойти нельзя.")
        return None

    sitekey = get_sitekey(html)
    if not sitekey:
        print("Не удалось найти data-sitekey reCAPTCHA на странице.")
        return None

    try:
        from twocaptcha import TwoCaptcha
        solver = TwoCaptcha(api_key)
        result = solver.recaptcha(sitekey=sitekey, url=page_url)
        token = result.get("code")
        if not token:
            print("2captcha не вернул токен:", result)
            return None
    except Exception as e:
        print("Ошибка 2captcha:", e)
        return None

    # Вставляем токен в g-recaptcha-response и вызываем callback, если есть
    page.evaluate(
        """
        (token) => {
            var textarea = document.querySelector('textarea[name="g-recaptcha-response"]');
            if (textarea) {
                textarea.innerHTML = token;
                textarea.value = token;
            }
            if (typeof ___grecaptcha_cfg !== 'undefined' && ___grecaptcha_cfg && ___grecaptcha_cfg.clients) {
                try {
                    var clients = Object.values(___grecaptcha_cfg.clients);
                    for (var i = 0; i < clients.length; i++) {
                        var c = clients[i];
                        if (c && c.callback) {
                            c.callback(token);
                            break;
                        }
                    }
                } catch (e) {}
            }
            var forms = document.querySelectorAll('form');
            for (var i = 0; i < forms.length; i++) {
                var form = forms[i];
                if (form.querySelector('[name="g-recaptcha-response"]')) {
                    form.submit();
                    return;
                }
            }
        }
        """,
        token,
    )

    # Ждём навигации после submit или обновления контента
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    try:
        page.wait_for_timeout(2000)
    except Exception:
        pass

    return page.content()


def fetch_with_playwright() -> Optional[str]:
    """
    Открывает RSS URL в Playwright. Если пришёл RSS — возвращает его содержимое.
    Если пришла HTML с капчей — решает через 2captcha и повторяет запрос, возвращает итоговый контент.
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        try:
            response = page.goto(RSS_URL, wait_until="domcontentloaded", timeout=20000)
            html = page.content()
            if is_rss_content(html):
                return html
            if has_recaptcha(html):
                print("Обнаружена капча, отправка на 2captcha...")
                new_html = solve_captcha_and_refresh(page, RSS_URL, html)
                if new_html and is_rss_content(new_html):
                    return new_html
                # После submit могла произойти навигация — пробуем снова загрузить RSS
                page.goto(RSS_URL, wait_until="domcontentloaded", timeout=20000)
                html = page.content()
                if is_rss_content(html):
                    return html
            return html
        finally:
            browser.close()
    return None


def write_entries_to_file(entries: List[dict], filepath: str) -> None:
    """Записывает в текстовый файл: ссылка, дата, краткое описание (каждая запись с новой строки, поля через табуляцию)."""
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for e in entries:
            link = e.get("link", "")
            date = e.get("date", "")
            desc = (e.get("description", "") or "").replace("\n", " ").strip()
            f.write(f"{link}\t{date}\t{desc}\n")


def main():
    print("Загрузка RSS:", RSS_URL)
    content = fetch_with_playwright()
    if not content:
        print("Не удалось получить контент.")
        return

    if not is_rss_content(content):
        print("Ответ не похож на RSS (возможно, капча или ошибка). Сохранён в cbr_last_response.html для отладки.")
        Path("cbr_last_response.html").write_text(content, encoding="utf-8")
        return

    entries = parse_rss_to_entries(content)
    print(f"Распознано записей: {len(entries)}")
    write_entries_to_file(entries, OUTPUT_FILE)
    print(f"Результат записан в: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
