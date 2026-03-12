# -*- coding: utf-8 -*-
"""
Конфигурация: ключи и настройки для CBR RSS и 2captcha.
Читает config.ini; переменные окружения переопределяют значения.
"""
import os
from pathlib import Path
from typing import Optional

_CONFIG: Optional[dict] = None


def _load_ini() -> dict:
    """Загружает config.ini в словарь секций и ключей."""
    out = {}
    path = Path(__file__).resolve().parent / "config.ini"
    if not path.exists():
        return out
    section = None
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip()
                out.setdefault(section, {})
                continue
            if "=" in line and section is not None:
                key, _, value = line.partition("=")
                out[section][key.strip()] = value.strip()
    return out


def get_config() -> dict:
    """Возвращает конфиг (кэшированный): секции и ключи из config.ini + env."""
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = _load_ini()
    return _CONFIG


def get_rss_url() -> str:
    # Для навр теперь используем HTML-страницу официального опубликования,
    # а не RSS-ленту.
    return (
        os.environ.get("CBR_RSS_URL")
        or get_config().get("cbr", {}).get("rss_url", "https://cbr.ru/analytics/na_vr/")
    )


def get_output_file() -> str:
    return (
        os.environ.get("CBR_OUTPUT_FILE")
        or get_config().get("cbr", {}).get("output_file", "cbr_navr_entries.txt")
    )


def get_last_response_file() -> str:
    return (
        get_config().get("cbr", {}).get("last_response_file", "cbr_last_response.html")
    )


def get_project_rss_url() -> str:
    return (
        os.environ.get("CBR_PROJECT_RSS_URL")
        or get_config().get("cbr", {}).get("project_rss_url", "https://cbr.ru/rss/project")
    )


def get_project_output_file() -> str:
    return (
        os.environ.get("CBR_PROJECT_OUTPUT_FILE")
        or get_config().get("cbr", {}).get("project_output_file", "cbr_project_entries.txt")
    )


def get_na_url() -> str:
    return (
        os.environ.get("CBR_NA_URL")
        or get_config().get("cbr", {}).get("na_url", "https://cbr.ru/na/")
    )


def get_na_output_file() -> str:
    return (
        os.environ.get("CBR_NA_OUTPUT_FILE")
        or get_config().get("cbr", {}).get("na_output_file", "cbr_na_entries.txt")
    )


def get_captcha_api_key() -> Optional[str]:
    """Ключ 2captcha: переменные окружения имеют приоритет над config.ini."""
    key = (
        os.environ.get("CAPTCHA_API_KEY")
        or os.environ.get("TWOCAPTCHA_API_KEY")
        or get_config().get("2captcha", {}).get("api_key", "").strip()
    )
    return key or None


def get_zai_api_key() -> Optional[str]:
    """
    Ключ Z.AI (glm-5) для постобработки текста na_vr.
    Приоритет: переменные окружения ZAI_API_KEY / ZAI_KEY, затем секция [zai] / api_key в config.ini.
    """
    key = (
        os.environ.get("ZAI_API_KEY")
        or os.environ.get("ZAI_KEY")
        or get_config().get("zai", {}).get("api_key", "").strip()
    )
    return key or None


def get_deepseek_api_key() -> Optional[str]:
    """
    Ключ DeepSeek API для постобработки текста na_vr.
    Приоритет: DEEPSEEK_API_KEY, затем секция [deepseek] / api_key в config.ini.
    """
    key = (
        os.environ.get("DEEPSEEK_API_KEY")
        or get_config().get("deepseek", {}).get("api_key", "").strip()
    )
    return key or None


def get_telegram_bot_token() -> Optional[str]:
    """
    Токен Telegram-бота.
    Приоритет: TELEGRAM_BOT_TOKEN, затем секция [telegram] / bot_token в config.ini.
    """
    key = (
        os.environ.get("TELEGRAM_BOT_TOKEN")
        or get_config().get("telegram", {}).get("bot_token", "").strip()
    )
    return key or None


def get_proxy() -> Optional[str]:
    """
    Прокси для всех HTTP-запросов.
    Форматы: http://user:pass@host:port  или  socks5://host:port
    Приоритет: переменная окружения PROXY, затем секция [proxy] / url в config.ini.
    Если не задан — возвращает None (прямое подключение).
    """
    val = (
        os.environ.get("PROXY")
        or os.environ.get("HTTP_PROXY")
        or get_config().get("proxy", {}).get("url", "").strip()
    )
    return val or None


def get_proxy_for_requests() -> Optional[dict]:
    """
    Возвращает словарь proxies для requests.get/post или None.
    Пример: {"http": "http://...", "https": "http://..."}
    """
    proxy = get_proxy()
    if not proxy:
        return None
    return {"http": proxy, "https": proxy}


def get_proxy_for_playwright() -> Optional[dict]:
    """
    Возвращает словарь proxy для Playwright browser.new_context() или None.
    Пример: {"server": "http://host:port", "username": "...", "password": "..."}
    """
    proxy = get_proxy()
    if not proxy:
        return None
    return {"server": proxy}