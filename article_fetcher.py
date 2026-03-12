# -*- coding: utf-8 -*-
"""
Загрузка и извлечение текста статьи по ссылке.
Поддерживаемые форматы: HTML, PDF, DOCX, DOC, RTF.

Для na_vr PDF используется OCR через Tesseract (PDF ЦБ РФ содержат
нестандартные шрифты — текстовая экстракция даёт мусор):
  1) PyMuPDF: рендер страниц в PNG → Tesseract OCR (rus+eng)
  2) pdf2image (Poppler) → Tesseract OCR  [если нет PyMuPDF]
  3) pdfminer.six  [текст может быть кривым, но лучше ничего]
  4) pypdf          [последний запасной]

Для остальных источников — общий _extract_pdf_text.
"""

from io import BytesIO
import re
from typing import List, Optional

import requests
from config import get_proxy_for_requests as _get_proxies
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
from bs4 import BeautifulSoup

try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None  # type: ignore[assignment]

try:
    from pdfminer.high_level import extract_text as pdfminer_extract_text
except Exception:
    pdfminer_extract_text = None  # type: ignore[assignment]

try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None  # type: ignore[assignment]

try:
    from pdf2image import convert_from_bytes
    import pytesseract
except Exception:
    convert_from_bytes = None  # type: ignore[assignment]
    pytesseract = None  # type: ignore[assignment]

try:
    import mammoth  # DOCX → текст
except Exception:
    mammoth = None  # type: ignore[assignment]

try:
    from docx import Document as DocxDocument  # python-docx
except Exception:
    DocxDocument = None  # type: ignore[assignment]

try:
    import striprtf.striprtf as _striprtf  # RTF → текст
except Exception:
    _striprtf = None  # type: ignore[assignment]


_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

def _looks_garbled(text: str) -> bool:
    """Текст почти без кириллицы считаем «кривым»."""
    if not text:
        return True
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return True
    cyr = sum(1 for ch in letters if "А" <= ch <= "я" or ch in "Ёё")
    return (cyr / float(len(letters))) < 0.3


def _cleanup_text(text: str) -> str:
    """Убираем лишние пробелы и более двух подряд пустых строк."""
    if not text:
        return ""
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    result = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    return result.strip()


# ---------------------------------------------------------------------------
# OCR через Tesseract
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Настройка пути к Tesseract из config.ini (до проверки доступности)
# ---------------------------------------------------------------------------
if pytesseract is not None:
    # 1. Пробуем взять путь из config.py
    try:
        from config import get_tesseract_cmd as _get_tesseract_cmd
        _tess_cmd = _get_tesseract_cmd()
        if _tess_cmd:
            pytesseract.pytesseract.tesseract_cmd = _tess_cmd
    except Exception:
        pass

    # 2. Стандартные пути для Windows если config не помог
    if not hasattr(pytesseract.pytesseract, "tesseract_cmd") or \
       pytesseract.pytesseract.tesseract_cmd in ("tesseract", "", None):
        import os
        _win_paths = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            os.path.join(os.environ.get("LOCALAPPDATA", ""),
                         r"Programs\Tesseract-OCR\tesseract.exe"),
            os.path.join(os.environ.get("APPDATA", ""),
                         r"Tesseract-OCR\tesseract.exe"),
        ]
        for _p in _win_paths:
            if os.path.isfile(_p):
                pytesseract.pytesseract.tesseract_cmd = _p
                break

# Проверяем доступность Tesseract один раз при загрузке модуля
_tesseract_available = False
if pytesseract is not None:
    try:
        pytesseract.get_tesseract_version()
        _tesseract_available = True
    except Exception:
        print(
            "Предупреждение: Tesseract не найден — OCR для PDF ЦБ РФ недоступен.\n"
            "  Установите: https://github.com/UB-Mannheim/tesseract/wiki\n"
            "  При установке выберите 'Additional language data → Russian'.\n"
            "  Или укажите путь в config.ini:\n"
            "  [tesseract]\n"
            "  cmd = C:\\Program Files\\Tesseract-OCR\\tesseract.exe"
        )


def _ocr_via_fitz_tesseract(data: bytes) -> str:
    """
    Рендерим каждую страницу PDF в PNG через PyMuPDF (300 dpi),
    затем распознаём через Tesseract.
    Единственный надёжный способ для PDF с нестандартными шрифтами ЦБ РФ.
    """
    if fitz is None or not _tesseract_available:
        return ""
    try:
        from PIL import Image
        doc = fitz.open(stream=data, filetype="pdf")
        parts = []
        mat = fitz.Matrix(300 / 72, 300 / 72)  # 300 dpi
        for page in doc:
            pix = page.get_pixmap(matrix=mat, colorspace=fitz.csGRAY)
            img = Image.open(BytesIO(pix.tobytes("png")))
            try:
                text = pytesseract.image_to_string(img, lang="rus+eng", config="--psm 6")
            except Exception as e:
                print(f"  Tesseract ошибка на странице {page.number}: {e}")
                return ""  # Tesseract недоступен — выходим сразу
            if text.strip():
                parts.append(text.strip())
        return "\n\n".join(parts)
    except Exception as e:
        print("Ошибка рендера PyMuPDF для Tesseract OCR:", e)
        return ""


def _ocr_via_pdf2image_tesseract(data: bytes) -> str:
    """Запасной OCR через pdf2image (Poppler) + Tesseract."""
    if convert_from_bytes is None or not _tesseract_available:
        return ""
    try:
        images = convert_from_bytes(data, dpi=300)
        parts = []
        for img in images:
            try:
                text = pytesseract.image_to_string(img, lang="rus+eng", config="--psm 6")
            except Exception:
                text = ""
            if text.strip():
                parts.append(text.strip())
        return "\n\n".join(parts)
    except Exception as e:
        print("Ошибка pdf2image + Tesseract OCR:", e)
        return ""


# ---------------------------------------------------------------------------
# Метод для na_vr
# ---------------------------------------------------------------------------

def _extract_pdf_text_navr(data: bytes) -> str:
    """
    Извлечение текста из PDF нормативных актов ЦБ РФ (na_vr).

    PDF документов ЦБ используют нестандартные встроенные шрифты без
    корректного Unicode-маппинга. Из-за этого PyMuPDF/pdfminer/pypdf
    возвращают мусор типа «П Л эк ние Б нк ссии».
    Единственное надёжное решение — OCR через Tesseract.
    """
    if not data:
        print("na_vr PDF: ✗ пустые данные (файл не скачался)")
        return ""

    # Проверяем что это действительно PDF
    if not data.startswith(b"%PDF"):
        print(f"na_vr PDF: ✗ не PDF-файл (первые байты: {data[:8]!r})")
        return ""

    print(f"na_vr PDF: размер {len(data)} байт")

    # 1. PyMuPDF рендер + Tesseract (быстро, локально, лучшее качество)
    if fitz is not None and _tesseract_available:
        text = _ocr_via_fitz_tesseract(data)
        if text and not _looks_garbled(text):
            print("na_vr PDF: ✓ PyMuPDF + Tesseract OCR")
            return _cleanup_text(text)

    # 2. pdf2image + Tesseract (если нет PyMuPDF)
    if convert_from_bytes is not None and _tesseract_available:
        text = _ocr_via_pdf2image_tesseract(data)
        if text and not _looks_garbled(text):
            print("na_vr PDF: ✓ pdf2image + Tesseract OCR")
            return _cleanup_text(text)

    # 3. pdfminer — текст может быть кривым из-за шрифтов, но возвращаем как есть
    if pdfminer_extract_text is not None:
        try:
            text = (pdfminer_extract_text(BytesIO(data)) or "").strip()
            if text:
                print("na_vr PDF: ⚠ pdfminer (возможны искажения шрифта)")
                return _cleanup_text(text)
            else:
                print("na_vr PDF: pdfminer вернул пустой текст")
        except Exception as e:
            print("pdfminer ошибка:", e)

    # 4. PyMuPDF текстовый слой (тоже может дать мусор, но лучше ничего)
    if fitz is not None:
        try:
            doc = fitz.open(stream=data, filetype="pdf")
            parts = [page.get_text("text") or "" for page in doc]
            text = "\n".join(parts).strip()
            if text:
                print("na_vr PDF: ⚠ PyMuPDF текстовый слой (возможны искажения)")
                return _cleanup_text(text)
            else:
                print("na_vr PDF: PyMuPDF текстовый слой пустой")
        except Exception as e:
            print("PyMuPDF ошибка:", e)

    # 5. pypdf
    if PdfReader is not None:
        try:
            reader = PdfReader(BytesIO(data))
            parts = [p.extract_text() or "" for p in reader.pages]
            text = "\n".join(parts).strip()
            if text:
                print("na_vr PDF: ⚠ pypdf (возможны искажения шрифта)")
                return _cleanup_text(text)
            else:
                print("na_vr PDF: pypdf вернул пустой текст")
        except Exception as e:
            print("pypdf ошибка:", e)

    print("na_vr PDF: ✗ все методы вернули пустой текст. Установите Tesseract для OCR.")
    return ""


# ---------------------------------------------------------------------------
# Общий метод (na, project и т.д.)
# ---------------------------------------------------------------------------

def _extract_pdf_text(data: bytes) -> str:
    """
    Общий извлекатель текста из PDF (для na и project).
    Порядок: Tesseract OCR → PyMuPDF текстовый слой → pdfminer → pypdf.
    """
    if fitz is not None and pytesseract is not None:
        text = _ocr_via_fitz_tesseract(data)
        if text and not _looks_garbled(text):
            return _cleanup_text(text)

    if convert_from_bytes is not None and pytesseract is not None:
        text = _ocr_via_pdf2image_tesseract(data)
        if text and not _looks_garbled(text):
            return _cleanup_text(text)

    if fitz is not None:
        try:
            doc = fitz.open(stream=data, filetype="pdf")
            parts = [page.get_text("text") or "" for page in doc]
            text = "\n".join(parts).strip()
            if text and not _looks_garbled(text):
                return _cleanup_text(text)
        except Exception as e:
            print("Ошибка PyMuPDF:", e)

    if pdfminer_extract_text is not None:
        try:
            text = (pdfminer_extract_text(BytesIO(data)) or "").strip()
            if text and not _looks_garbled(text):
                return _cleanup_text(text)
        except Exception as e:
            print("Ошибка pdfminer:", e)

    if PdfReader is not None:
        try:
            reader = PdfReader(BytesIO(data))
            parts = [p.extract_text() or "" for p in reader.pages]
            text = "\n".join(parts).strip()
            if text and not _looks_garbled(text):
                return _cleanup_text(text)
        except Exception as e:
            print("Ошибка pypdf:", e)

    return ""


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

def _extract_html_text(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for selector in ("article", "div.content", "div#content", "div.main", "div.l-page", "main"):
        el = soup.select_one(selector)
        if el:
            return el.get_text(separator="\n", strip=True)
    body = soup.body or soup
    return body.get_text(separator="\n", strip=True)


# ---------------------------------------------------------------------------
# DOCX / DOC / RTF
# ---------------------------------------------------------------------------

def _extract_docx_text(data: bytes) -> str:
    """Извлекает текст из DOCX (mammoth → python-docx → zipfile fallback)."""

    # 1. mammoth — лучше сохраняет структуру заголовков и параграфов
    if mammoth is not None:
        try:
            result = mammoth.extract_raw_text(BytesIO(data))
            text = (result.value or "").strip()
            if text and len(text) > 50:
                return _cleanup_text(text)
        except Exception as e:
            print("mammoth ошибка:", e)

    # 2. python-docx
    if DocxDocument is not None:
        try:
            doc = DocxDocument(BytesIO(data))
            parts = [p.text for p in doc.paragraphs if p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            parts.append(cell.text.strip())
            text = "\n".join(parts).strip()
            if text and len(text) > 50:
                return _cleanup_text(text)
        except Exception as e:
            print("python-docx ошибка:", e)

    # 3. zipfile — DOCX это ZIP, внутри word/document.xml
    try:
        import zipfile
        import xml.etree.ElementTree as ET
        with zipfile.ZipFile(BytesIO(data)) as z:
            if "word/document.xml" in z.namelist():
                xml_data = z.read("word/document.xml")
                root = ET.fromstring(xml_data)
                texts = [
                    node.text for node in
                    root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")
                    if node.text
                ]
                text = " ".join(texts).strip()
                if text and len(text) > 50:
                    return _cleanup_text(text)
    except Exception as e:
        print("zipfile/xml ошибка при чтении DOCX:", e)

    return ""


def _extract_doc_text(data: bytes) -> str:
    """
    Извлекает текст из старого бинарного формата .doc (Word97/OLE2).

    Стратегии по порядку надёжности:
    1) olefile — читает WordDocument + таблицу строк через OLE2 (без внешних инструментов)
    2) LibreOffice headless — конвертирует .doc → .txt
    3) docx2txt (с правильной обработкой временных файлов на Windows)
    4) Попытка прочитать как DOCX / RTF
    """
    import tempfile, os, subprocess

    # 1. olefile — сканирование UTF-16LE последовательностей из WordDocument потока
    # Word97 хранит текст в UTF-16LE внутри потока WordDocument.
    # Вместо парсинга сложного FIB-заголовка сканируем весь поток
    # и вытаскиваем все читаемые кириллические/латинские последовательности.
    try:
        import olefile  # type: ignore[import]
        ole = olefile.OleFileIO(BytesIO(data))
        if ole.exists("WordDocument"):
            wdoc = ole.openstream("WordDocument").read()
            parts = []
            current: list = []
            i = 0
            while i < len(wdoc) - 1:
                cp = int.from_bytes(wdoc[i:i+2], "little")
                if (
                    0x0400 <= cp <= 0x04FF  # кириллица
                    or 0x0020 <= cp <= 0x007E  # ASCII печатные
                    or cp in (0x000A, 0x000D, 0x0009)  # пробельные
                ):
                    current.append(chr(cp))
                else:
                    if len(current) >= 4:
                        parts.append("".join(current))
                    current = []
                i += 2
            if len(current) >= 4:
                parts.append("".join(current))

            text = "\n".join(parts)
            text = re.sub(r"\s+", " ", text).strip()
            if text and len(text) > 50 and not _looks_garbled(text):
                return _cleanup_text(text)
    except Exception as e:
        print("olefile ошибка:", e)

    # 2. LibreOffice headless
    try:
        lo_paths = [
            "libreoffice", "soffice",
            "/usr/bin/libreoffice", "/usr/bin/soffice",
            "/usr/lib/libreoffice/program/soffice",
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ]
        lo_cmd = None
        for p in lo_paths:
            try:
                r = subprocess.run([p, "--version"], capture_output=True, timeout=5)
                if r.returncode == 0:
                    lo_cmd = p
                    break
            except Exception:
                continue

        if lo_cmd:
            with tempfile.TemporaryDirectory() as tmpdir:
                doc_path = os.path.join(tmpdir, "input.doc")
                with open(doc_path, "wb") as f:
                    f.write(data)
                subprocess.run(
                    [lo_cmd, "--headless", "--convert-to", "txt:Text",
                     "--outdir", tmpdir, doc_path],
                    capture_output=True, timeout=60,
                )
                txt_path = os.path.join(tmpdir, "input.txt")
                if os.path.exists(txt_path):
                    text = open(txt_path, encoding="utf-8", errors="replace").read().strip()
                    if text and len(text) > 50 and not _looks_garbled(text):
                        return _cleanup_text(text)
    except Exception as e:
        print("LibreOffice .doc ошибка:", e)

    # 3. docx2txt — исправленный вариант для Windows
    # На Windows нельзя удалить файл пока он открыт,
    # поэтому закрываем хэндл до вызова unlink
    try:
        import docx2txt  # type: ignore[import]
        tmp_fd, tmp_path = tempfile.mkstemp(suffix=".doc")
        try:
            os.write(tmp_fd, data)
            os.close(tmp_fd)   # закрываем дескриптор ДО обработки
            tmp_fd = -1
            text = docx2txt.process(tmp_path)
            if text and len(text.strip()) > 50 and not _looks_garbled(text):
                return _cleanup_text(text)
        finally:
            if tmp_fd != -1:
                try:
                    os.close(tmp_fd)
                except Exception:
                    pass
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
    except Exception as e:
        print("docx2txt .doc ошибка:", e)

    # 4. Попытка прочитать как DOCX (иногда .doc — переименованный .docx)
    text = _extract_docx_text(data)
    if text:
        return text

    # 5. Попытка прочитать как RTF
    if data[:1] == b"{":
        text = _extract_rtf_text(data)
        if text:
            return text

    print(".doc: не удалось извлечь текст ни одним методом")
    return ""


def _extract_rtf_text(data: bytes) -> str:
    """Извлекает текст из RTF."""
    if _striprtf is not None:
        try:
            text = _striprtf.rtf_to_text(data.decode("cp1251", errors="replace"))
            if text and len(text) > 50:
                return _cleanup_text(text)
        except Exception as e:
            print("striprtf ошибка:", e)

    # Простой fallback — убираем RTF-теги регулярками
    try:
        raw = data.decode("cp1251", errors="replace")
        # Убираем RTF-команды вида \word и \word123
        text = re.sub(r"\\[a-z]+\-?\d*\s?", " ", raw)
        # Убираем фигурные скобки
        text = re.sub(r"[{}]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        if text and len(text) > 50:
            return _cleanup_text(text)
    except Exception as e:
        print("RTF fallback ошибка:", e)

    return ""


# ---------------------------------------------------------------------------
# Определение типа файла по Content-Type и URL
# ---------------------------------------------------------------------------

def _detect_file_type(content_type: str, url: str) -> str:
    """
    Возвращает тип файла: 'pdf', 'docx', 'doc', 'rtf', 'html'.
    """
    ct = content_type.lower()
    url_lower = url.lower()

    if "pdf" in ct or url_lower.endswith(".pdf") or "/UniDbQuery/File/" in url:
        return "pdf"

    if (
        "officedocument.wordprocessingml" in ct
        or "vnd.openxmlformats" in ct
        or url_lower.endswith(".docx")
    ):
        return "docx"

    if (
        "msword" in ct
        or "application/doc" in ct
        or url_lower.endswith(".doc")
    ):
        # DOC (старый бинарный формат) — пробуем как DOCX, если не выйдет — как текст
        return "doc"

    if "rtf" in ct or url_lower.endswith(".rtf"):
        return "rtf"

    return "html"


# ---------------------------------------------------------------------------
# Публичная функция
# ---------------------------------------------------------------------------

# Домены с проблемными SSL-сертификатами
_SSL_NO_VERIFY_HOSTS = {
    "www.nalog.gov.ru",
    "nalog.gov.ru",
    "nalog.ru",
}


def _ssl_verify(url: str) -> bool:
    """Возвращает False для доменов с проблемными SSL-сертификатами."""
    try:
        from urllib.parse import urlparse
        host = urlparse(url).hostname or ""
        return host not in _SSL_NO_VERIFY_HOSTS
    except Exception:
        return True


def fetch_article_text(url: str, timeout: int = 20, pdf_source: Optional[str] = None) -> str:
    """
    Скачивает файл по ссылке и извлекает текст.
    Поддерживаемые форматы: HTML, PDF, DOCX, DOC, RTF.

    pdf_source="navr" — OCR-метод для PDF ЦБ РФ (na_vr) с нестандартными шрифтами.
    """
    if not url:
        return ""
    try:
        resp = requests.get(
            url,
            headers=_HEADERS,
            timeout=timeout,
            proxies=_get_proxies(),
            verify=_ssl_verify(url),
        )
    except Exception as e:
        print("Не удалось скачать статью:", url, e)
        return ""

    content_type = resp.headers.get("Content-Type") or ""
    file_type = _detect_file_type(content_type, url)
    data = resp.content or b""

    if file_type == "pdf":
        if pdf_source == "navr":
            return _extract_pdf_text_navr(data)
        return _extract_pdf_text(data)

    if file_type == "docx":
        text = _extract_docx_text(data)
        if text:
            return text
        try:
            return _extract_html_text(data.decode("utf-8", errors="replace"))
        except Exception:
            return ""

    if file_type == "doc":
        # Определяем подформат по магическим байтам:
        # OLE2/Word97: D0 CF 11 E0 — настоящий бинарный .doc
        # RTF:         {\ — текстовый формат
        # ZIP/DOCX:    PK — переименованный .docx
        if data[:4] == b"\xd0\xcf\x11\xe0":
            return _extract_doc_text(data)
        elif data[:2] == b"PK":
            return _extract_docx_text(data)
        elif data[:1] == b"{":
            return _extract_rtf_text(data)
        else:
            # Пробуем все варианты по очереди
            return (
                _extract_doc_text(data)
                or _extract_docx_text(data)
                or _extract_rtf_text(data)
            )

    if file_type == "rtf":
        return _extract_rtf_text(data)

    # HTML
    if not resp.encoding:
        resp.encoding = resp.apparent_encoding or "utf-8"
    return _extract_html_text(resp.text or "")