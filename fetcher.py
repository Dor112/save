# -*- coding: utf-8 -*-
"""
Загрузка страницы RSS через Playwright с применением playwright-stealth.
"""
from typing import Optional

from playwright.sync_api import sync_playwright

from config import get_rss_url, get_last_response_file, get_proxy_for_playwright
from rss_parser import is_rss_content, has_recaptcha
from captcha_solver import solve_captcha_and_refresh
from pathlib import Path


def fetch_with_playwright(rss_url: Optional[str] = None) -> Optional[str]:
    """
    Открывает RSS URL в Playwright (с stealth). Если пришёл RSS — возвращает его.
    Если пришла HTML с капчей — решает через 2captcha и повторяет, возвращает итоговый контент.
    """
    url = rss_url or get_rss_url()
    with sync_playwright() as p:
        _proxy = get_proxy_for_playwright()
        browser = p.chromium.launch(headless=True, proxy=_proxy)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            proxy=_proxy,
        )
        try:
            from playwright_stealth import Stealth
            Stealth().apply_stealth_sync(context)
        except Exception as e:
            print("Предупреждение: playwright_stealth не применён:", e)
        page = context.new_page()
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
            html = page.content()
            if is_rss_content(html):
                return html
            if has_recaptcha(html):
                print("Обнаружена капча, отправка на 2captcha...")
                new_html = solve_captcha_and_refresh(page, url, html)
                if new_html and is_rss_content(new_html):
                    return new_html
                page.goto(url, wait_until="domcontentloaded", timeout=20000)
                html = page.content()
                if is_rss_content(html):
                    return html
            return html
        finally:
            browser.close()
    return None


def save_last_response(content: str) -> None:
    """Сохраняет HTML ответа в файл для отладки."""
    path = Path(get_last_response_file())
    path.write_text(content, encoding="utf-8")
    print(f"Ответ сохранён в {path} для отладки.")