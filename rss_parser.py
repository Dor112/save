# -*- coding: utf-8 -*-
"""
Парсинг RSS и определение капчи по контенту страницы.
"""
import re
from typing import List, Optional

from bs4 import BeautifulSoup


def is_rss_content(html: str) -> bool:
    """Проверяет, что контент — это RSS (XML), а не HTML с капчей."""
    text = (html or "").strip()
    if not text:
        return False
    # Прямой XML
    if text.startswith("<?xml") or text.startswith("<rss") or "<rss " in text[:500]:
        return True
    # RSS, обёрнутый в HTML (браузер отдаёт страницу с <pre> и экранированием)
    if "&lt;rss" in text or "&lt;?xml" in text:
        return True
    return False


def extract_rss_from_response(content: str) -> str:
    """
    Если ответ — это HTML с RSS внутри (например в <pre> с &lt;rss), извлекает и
    раскодирует XML. Иначе возвращает content как есть.
    """
    if is_rss_content(content) and not content.strip().lower().startswith("<html"):
        return content
    text = (content or "").strip()
    if "&lt;rss" not in text and "&lt;?xml" not in text:
        return content
    try:
        soup = BeautifulSoup(text, "html.parser")
        pre = soup.find("pre")
        if pre is not None:
            # Текст внутри <pre> при парсинге HTML уже раскодирован (например &lt; -> <)
            inner = pre.get_text(separator="\n")
            if inner.strip().startswith("<?xml") or "<rss" in inner[:500]:
                return inner
        # Иначе ищем кусок с RSS и раскодируем вручную
        import html
        start = text.find("&lt;?xml")
        if start == -1:
            start = text.find("&lt;rss")
        if start != -1:
            end = text.rfind("&lt;/rss&gt;")
            if end != -1:
                end += len("&lt;/rss&gt;")
                decoded = html.unescape(text[start:end])
                if "<rss" in decoded:
                    return decoded
    except Exception:
        pass
    return content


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
    """Парсит RSS XML и возвращает список словарей с link, date, title, description."""
    soup = BeautifulSoup(xml_content, "xml")
    entries = []
    for item in soup.find_all("item"):
        link = item.find("link") or item.find("guid")
        link = (link.get_text().strip() if link else "").strip()
        if not link and item.find("guid"):
            link = item.find("guid").get_text().strip()
        pub = item.find("pubDate")
        date = pub.get_text().strip() if pub else ""
        title_el = item.find("title")
        title = (title_el.get_text().strip() if title_el else "").strip()
        desc = item.find("description")
        description = (desc.get_text().strip() if desc else "").strip()
        if not description and title:
            description = title
        entries.append({"link": link, "date": date, "title": title, "description": description})
    return entries
