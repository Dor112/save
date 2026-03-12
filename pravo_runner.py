# -*- coding: utf-8 -*-
"""
Логика запуска парсинга 6 разделов publication.pravo.gov.ru.
"""
import requests
from config import get_proxy_for_requests as _get_proxies

from pravo_parser import (
    SECTIONS, OUTPUT_FILES, crawl_pravo_section, extract_doc_links,
)
from storage import append_entries, get_existing_links

_LIMIT = 10

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

BASE_URL = "http://publication.pravo.gov.ru"


# ---------------------------------------------------------------------------
# Получение HTML страницы раздела (без Playwright — сайт не требует JS)
# ---------------------------------------------------------------------------

def _fetch_html(url: str) -> str:
    """Загружает HTML страницы через requests (сайт статический)."""
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=20, proxies=_get_proxies())
        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text or ""
    except Exception as e:
        print(f"Ошибка загрузки {url}: {e}")
        return ""


_MAX_PDF_SIZE = 50 * 1024 * 1024  # 50 МБ


def _fetch_bytes(url: str) -> bytes:
    """Скачивает файл как байты с ограничением размера 50 МБ."""
    try:
        with requests.get(url, headers=_HEADERS, timeout=60, stream=True, proxies=_get_proxies()) as resp:
            # Проверяем Content-Length до скачивания
            content_length = resp.headers.get("Content-Length")
            if content_length and int(content_length) > _MAX_PDF_SIZE:
                size_mb = int(content_length) / 1024 / 1024
                print(f"    Пропуск: файл слишком большой ({size_mb:.1f} МБ > 50 МБ)")
                return b""

            # Скачиваем с контролем размера
            chunks = []
            downloaded = 0
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    downloaded += len(chunk)
                    if downloaded > _MAX_PDF_SIZE:
                        size_mb = downloaded / 1024 / 1024
                        print(f"    Пропуск: файл превысил 50 МБ при скачивании")
                        return b""
                    chunks.append(chunk)
            return b"".join(chunks)
    except Exception as e:
        print(f"Ошибка скачивания {url}: {e}")
        return b""


# ---------------------------------------------------------------------------
# OCR через Tesseract (тот же что в article_fetcher)
# ---------------------------------------------------------------------------

def _make_ocr_fn():
    """
    Возвращает функцию OCR для PDF-сканов.
    Использует PyMuPDF + Tesseract (как в article_fetcher._ocr_via_fitz_tesseract).
    """
    try:
        import fitz
        import pytesseract
        from PIL import Image
        from io import BytesIO

        # Применяем настройку пути к Tesseract из article_fetcher
        try:
            from article_fetcher import _tesseract_available
            if not _tesseract_available:
                print("  Предупреждение: Tesseract недоступен, OCR сканов будет пропущен")
                return _ocr_fallback
        except ImportError:
            pass

        def _ocr(data: bytes) -> str:
            if not data:
                return ""
            try:
                doc = fitz.open(stream=data, filetype="pdf")
                parts = []
                mat = fitz.Matrix(300 / 72, 300 / 72)
                for page in doc:
                    pix = page.get_pixmap(matrix=mat, colorspace=fitz.csGRAY)
                    img = Image.open(BytesIO(pix.tobytes("png")))
                    text = pytesseract.image_to_string(img, lang="rus+eng", config="--psm 6")
                    if text.strip():
                        parts.append(text.strip())
                return "\n\n".join(parts)
            except Exception as e:
                print(f"    OCR (fitz+tesseract) ошибка: {e}")
                return ""

        return _ocr

    except ImportError:
        pass

    # Fallback: pdf2image + Tesseract
    try:
        from pdf2image import convert_from_bytes
        import pytesseract

        def _ocr_pdf2img(data: bytes) -> str:
            try:
                images = convert_from_bytes(data, dpi=300)
                parts = []
                for img in images:
                    text = pytesseract.image_to_string(img, lang="rus+eng", config="--psm 6")
                    if text.strip():
                        parts.append(text.strip())
                return "\n\n".join(parts)
            except Exception as e:
                print(f"    OCR (pdf2image+tesseract) ошибка: {e}")
                return ""

        return _ocr_pdf2img

    except ImportError:
        pass

    print("  Предупреждение: PyMuPDF и pdf2image недоступны. OCR сканов невозможен.")
    return _ocr_fallback


def _ocr_fallback(data: bytes) -> str:
    """Заглушка когда OCR недоступен."""
    return ""


# ---------------------------------------------------------------------------
# Универсальная функция запуска одного раздела
# ---------------------------------------------------------------------------

def _run_section(source_tag: str) -> None:
    section_path = SECTIONS[source_tag]
    output_file  = OUTPUT_FILES[source_tag]
    url = BASE_URL + section_path

    print(f"Загрузка раздела: {url}")
    html = _fetch_html(url)
    if not html:
        print("  Не удалось получить HTML раздела.")
        return

    ocr_fn = _make_ocr_fn()

    entries = crawl_pravo_section(
        section_html=html,
        source_tag=source_tag,
        fetch_fn=_fetch_bytes,
        ocr_fn=ocr_fn,
        max_docs=_LIMIT,
    )

    if not entries:
        print(f"  Документы не найдены [{source_tag}]")
        return

    existing = len(get_existing_links(output_file))
    added = append_entries(entries, output_file)
    print(f"  Было: {existing}. Добавлено: {added}. Файл: {output_file}")


# ---------------------------------------------------------------------------
# Публичные функции для каждого раздела
# ---------------------------------------------------------------------------

def run_pravo_president():
    _run_section("pravo_president")

def run_pravo_government():
    _run_section("pravo_government")

def run_pravo_cbr():
    _run_section("pravo_cbr")

def run_pravo_fas():
    _run_section("pravo_fas")

def run_pravo_rkn():
    _run_section("pravo_rkn")

def run_pravo_rospotreb():
    _run_section("pravo_rospotreb")