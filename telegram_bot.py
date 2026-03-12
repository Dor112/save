# -*- coding: utf-8 -*-
"""
Telegram-бот для просмотра нормативных актов.

Главное меню — кнопки по 2 в ряд + отдельная кнопка «📬 Подписки».
Подписки — отдельный экран с кнопкой на каждый раздел (✅/☐ статус).
"""
import asyncio
from datetime import datetime
import email.utils
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Set

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton

from config import (
    get_output_file,
    get_project_output_file,
    get_na_output_file,
    get_telegram_bot_token,
)
from fns_runner import FNS_LETTERS_FILE, FNS_NORMATIV_FILE, FNS_DOCS_FILE
from pravo_runner import OUTPUT_FILES as PRAVO_OUTPUT_FILES


# ---------------------------------------------------------------------------
# Секции и метки
# ---------------------------------------------------------------------------

SECTION_NAVR             = "na_vr"
SECTION_PROJECT          = "project"
SECTION_NA               = "na"
SECTION_FNS_LET          = "fns_letters"
SECTION_FNS_NORM         = "fns_normativ"
SECTION_FNS_DOCS         = "fns_docs"
SECTION_PRAVO_PRESIDENT  = "pravo_president"
SECTION_PRAVO_GOVERNMENT = "pravo_government"
SECTION_PRAVO_CBR        = "pravo_cbr"
SECTION_PRAVO_FAS        = "pravo_fas"
SECTION_PRAVO_RKN        = "pravo_rkn"
SECTION_PRAVO_ROSPOTREB  = "pravo_rospotreb"

SECTION_LABELS: Dict[str, str] = {
    SECTION_NAVR:             "🏦 ЦБ: Нормативные акты",
    SECTION_PROJECT:          "🏦 ЦБ: Проекты актов",
    SECTION_NA:               "🏦 ЦБ: Правовые акты",
    SECTION_FNS_LET:          "🧾 ФНС: Письма",
    SECTION_FNS_NORM:         "🧾 ФНС: Норм. акты",
    SECTION_FNS_DOCS:         "🧾 ФНС: Документы",
    SECTION_PRAVO_PRESIDENT:  "📜 Президент РФ",
    SECTION_PRAVO_GOVERNMENT: "📜 Правительство РФ",
    SECTION_PRAVO_CBR:        "📜 Банк России",
    SECTION_PRAVO_FAS:        "📜 ФАС России",
    SECTION_PRAVO_RKN:        "📜 Роскомнадзор",
    SECTION_PRAVO_ROSPOTREB:  "📜 Роспотребнадзор",
}

ALL_SECTIONS = list(SECTION_LABELS.keys())

# Пары кнопок для главного меню и меню подписок
MENU_PAIRS = [
    (SECTION_NAVR,            SECTION_PROJECT),
    (SECTION_NA,              SECTION_FNS_LET),
    (SECTION_FNS_NORM,        SECTION_FNS_DOCS),
    (SECTION_PRAVO_PRESIDENT, SECTION_PRAVO_GOVERNMENT),
    (SECTION_PRAVO_CBR,       SECTION_PRAVO_FAS),
    (SECTION_PRAVO_RKN,       SECTION_PRAVO_ROSPOTREB),
]

# Служебные кнопки
BTN_SUBS     = "📬 Подписки"
BTN_UPDATE   = "🔄 Обновить данные"
BTN_BACK     = "◀️ Главное меню"
BTN_SUB_ALL  = "✅ Подписаться на все"
BTN_UNSUB_ALL = "❌ Отписаться от всех"

# Режимы: main / subs / date
USER_STATE: Dict[int, Dict] = {}
STATE_FILE = Path(__file__).resolve().parent / "telegram_bot_state.json"


# ---------------------------------------------------------------------------
# Хранилище состояния
# ---------------------------------------------------------------------------

def _load_state() -> Dict:
    if not STATE_FILE.exists():
        return {"subscriptions": {}, "last_links": {}}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"subscriptions": {}, "last_links": {}}


def _save_state(state: Dict) -> None:
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _get_subs(state: Dict, chat_id: int) -> Set[str]:
    return set(state.get("subscriptions", {}).get(str(chat_id), []))


def _set_subs(state: Dict, chat_id: int, sections: Set[str]) -> None:
    state.setdefault("subscriptions", {})[str(chat_id)] = sorted(sections)


# ---------------------------------------------------------------------------
# Клавиатуры
# ---------------------------------------------------------------------------

def _kb_main() -> ReplyKeyboardMarkup:
    rows = []
    for a, b in MENU_PAIRS:
        rows.append([
            KeyboardButton(text=SECTION_LABELS[a]),
            KeyboardButton(text=SECTION_LABELS[b]),
        ])
    rows.append([KeyboardButton(text=BTN_SUBS), KeyboardButton(text=BTN_UPDATE)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def _kb_subs(chat_id: int, state: Dict) -> ReplyKeyboardMarkup:
    subs = _get_subs(state, chat_id)
    rows = []
    for a, b in MENU_PAIRS:
        rows.append([
            KeyboardButton(text=("✅ " if a in subs else "☐ ") + SECTION_LABELS[a]),
            KeyboardButton(text=("✅ " if b in subs else "☐ ") + SECTION_LABELS[b]),
        ])
    rows.append([KeyboardButton(text=BTN_SUB_ALL), KeyboardButton(text=BTN_UNSUB_ALL)])
    rows.append([KeyboardButton(text=BTN_BACK)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


# ---------------------------------------------------------------------------
# Утилиты
# ---------------------------------------------------------------------------

def _section_by_label(text: str) -> Optional[str]:
    """Находит секцию по тексту кнопки (с возможным ✅/☐ префиксом)."""
    clean = re.sub(r"^[✅☐]\s*", "", text).strip()
    for s, label in SECTION_LABELS.items():
        if label == clean:
            return s
    return None


def _get_file(section: str) -> str:
    return {
        SECTION_NAVR:             get_output_file(),
        SECTION_PROJECT:          get_project_output_file(),
        SECTION_NA:               get_na_output_file(),
        SECTION_FNS_LET:          FNS_LETTERS_FILE,
        SECTION_FNS_NORM:         FNS_NORMATIV_FILE,
        SECTION_FNS_DOCS:         FNS_DOCS_FILE,
        SECTION_PRAVO_PRESIDENT:  PRAVO_OUTPUT_FILES["pravo_president"],
        SECTION_PRAVO_GOVERNMENT: PRAVO_OUTPUT_FILES["pravo_government"],
        SECTION_PRAVO_CBR:        PRAVO_OUTPUT_FILES["pravo_cbr"],
        SECTION_PRAVO_FAS:        PRAVO_OUTPUT_FILES["pravo_fas"],
        SECTION_PRAVO_RKN:        PRAVO_OUTPUT_FILES["pravo_rkn"],
        SECTION_PRAVO_ROSPOTREB:  PRAVO_OUTPUT_FILES["pravo_rospotreb"],
    }[section]


def _read_entries(path: str) -> List[Dict[str, str]]:
    p = Path(path)
    if not p.exists():
        return []
    blocks = [b.strip() for b in p.read_text(encoding="utf-8").split("---") if b.strip()]
    entries = []
    for block in blocks:
        data: Dict[str, str] = {}
        body: List[str] = []
        in_body = False
        for line in [l.strip() for l in block.splitlines() if l.strip()]:
            if not in_body and line.startswith("Заголовок:"):
                data["title"] = line[len("Заголовок:"):].strip()
            elif not in_body and line.startswith("Дата:"):
                data["date"] = line[len("Дата:"):].strip()
            elif not in_body and line.startswith("Ссылка:"):
                data["link"] = line[len("Ссылка:"):].strip()
            elif not in_body and line.startswith("Описание:"):
                data["description"] = line[len("Описание:"):].strip()
            elif not in_body and line == "Текст:":
                in_body = True
            elif in_body:
                body.append(line)
        if body:
            data["text"] = "\n".join(body).strip()
        if data:
            entries.append(data)
    return entries


def _parse_date(s: str) -> Optional[datetime]:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    try:
        dt = email.utils.parsedate_to_datetime(s)
        return dt.replace(tzinfo=None) if dt and dt.tzinfo else dt
    except Exception:
        pass
    m = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", s)
    if m:
        try:
            return datetime.strptime(m.group(1), "%d.%m.%Y")
        except ValueError:
            pass
    return None


def _entry_date(e: Dict[str, str]) -> Optional[datetime]:
    return _parse_date(e.get("date") or e.get("description") or "")


def _fmt_entry(e: Dict[str, str], prefix: str = "") -> str:
    parts = []
    if prefix:
        parts.append(prefix)
    if e.get("title"):
        parts.append(f"📄 {e['title']}")
    if e.get("date"):
        parts.append(f"📅 {e['date']}")
    if e.get("description"):
        parts.append(f"ℹ️ {e['description']}")
    if e.get("link"):
        parts.append(f"🔗 {e['link']}")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Обработчики
# ---------------------------------------------------------------------------

async def cmd_start(message: Message) -> None:
    USER_STATE[message.chat.id] = {"mode": "main"}
    await message.answer(
        "Выберите раздел для просмотра записей\n"
        "или нажмите «📬 Подписки» для настройки уведомлений.\n\n"
        "/update — принудительно обновить данные",
        reply_markup=_kb_main(),
    )


async def cmd_update(message: Message) -> None:
    await message.answer("⏳ Обновляю данные, подождите...")
    try:
        await asyncio.get_event_loop().run_in_executor(None, _run_parsers)
        await message.answer("✅ Данные обновлены.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")


def _run_parsers() -> None:
    from main import main as run_navr
    from project_main import main as run_project
    from na_main import main as run_na
    from fns_runner import run_fns_letters, run_fns_normativ, run_fns_docs
    from pravo_runner import (
        run_pravo_president, run_pravo_government, run_pravo_cbr,
        run_pravo_fas, run_pravo_rkn, run_pravo_rospotreb,
    )
    run_navr(); run_project(); run_na()
    run_fns_letters(); run_fns_normativ(); run_fns_docs()
    run_pravo_president(); run_pravo_government(); run_pravo_cbr()
    run_pravo_fas(); run_pravo_rkn(); run_pravo_rospotreb()


async def handle_message(message: Message) -> None:
    text  = (message.text or "").strip()
    cid   = message.chat.id
    state = _load_state()
    user  = USER_STATE.get(cid, {"mode": "main"})
    mode  = user.get("mode", "main")

    # ── Кнопка «Обновить данные» ─────────────────────────────────────────
    if text == BTN_UPDATE:
        await cmd_update(message)
        return

    # ── Кнопка «Подписки» ────────────────────────────────────────────────
    if text == BTN_SUBS:
        USER_STATE[cid] = {"mode": "subs"}
        subs = _get_subs(state, cid)
        await message.answer(
            f"📬 Подписки на обновления\n"
            f"Активных: {len(subs)} из {len(ALL_SECTIONS)}\n\n"
            "Нажмите на раздел чтобы подписаться или отписаться:",
            reply_markup=_kb_subs(cid, state),
        )
        return

    # ── Режим подписок ────────────────────────────────────────────────────
    if mode == "subs":
        if text == BTN_BACK:
            USER_STATE[cid] = {"mode": "main"}
            await message.answer("Главное меню:", reply_markup=_kb_main())
            return

        if text == BTN_SUB_ALL:
            _set_subs(state, cid, set(ALL_SECTIONS))
            _save_state(state)
            await message.answer(
                f"✅ Подписались на все {len(ALL_SECTIONS)} разделов.",
                reply_markup=_kb_subs(cid, state),
            )
            return

        if text == BTN_UNSUB_ALL:
            _set_subs(state, cid, set())
            _save_state(state)
            await message.answer(
                "❌ Отписались от всех разделов.",
                reply_markup=_kb_subs(cid, state),
            )
            return

        section = _section_by_label(text)
        if section:
            subs = _get_subs(state, cid)
            if section in subs:
                subs.discard(section)
                reply = f"🔕 Отписались: {SECTION_LABELS[section]}"
            else:
                subs.add(section)
                reply = f"🔔 Подписались: {SECTION_LABELS[section]}"
            _set_subs(state, cid, subs)
            _save_state(state)
            await message.answer(reply, reply_markup=_kb_subs(cid, state))
            return

        await message.answer("Выберите раздел:", reply_markup=_kb_subs(cid, state))
        return

    # ── Выбор раздела из главного меню ───────────────────────────────────
    section = _section_by_label(text)
    if section:
        USER_STATE[cid] = {"mode": "date", "section": section}
        await message.answer(
            f"Раздел: {SECTION_LABELS[section]}\n"
            "Введите дату (YYYY-MM-DD или DD.MM.YYYY) —\n"
            "покажу записи начиная с этой даты."
        )
        return

    # ── Ввод даты ─────────────────────────────────────────────────────────
    if mode == "date":
        section = user.get("section")
        if not section:
            USER_STATE[cid] = {"mode": "main"}
            await message.answer("Выберите раздел:", reply_markup=_kb_main())
            return

        from_date = _parse_date(text)
        if not from_date:
            await message.answer(
                "Не удалось распознать дату.\n"
                "Введите в формате YYYY-MM-DD или DD.MM.YYYY."
            )
            return

        entries = _read_entries(_get_file(section))
        filtered = []
        for e in entries:
            d = _entry_date(e)
            if d is None:
                if section == SECTION_NA:
                    filtered.append(e)
            elif d >= from_date:
                filtered.append(e)

        if not filtered:
            await message.answer(
                f"Записей в «{SECTION_LABELS[section]}» "
                f"с {from_date.strftime('%d.%m.%Y')} не найдено."
            )
            return

        filtered.sort(key=lambda e: _entry_date(e) or datetime.min, reverse=True)
        await message.answer(f"Найдено: {len(filtered)} записей")

        for e in filtered[:20]:
            msg = _fmt_entry(e)
            try:
                await message.answer(msg)
            except Exception:
                await message.answer(msg[:4000])
        return

    # Fallback
    USER_STATE[cid] = {"mode": "main"}
    await message.answer("Выберите раздел:", reply_markup=_kb_main())


# ---------------------------------------------------------------------------
# Фоновая рассылка
# ---------------------------------------------------------------------------

async def _poll(bot: Bot, interval: int = 600) -> None:
    while True:
        await asyncio.sleep(interval)
        state = _load_state()
        subscriptions: Dict[str, List[str]] = state.get("subscriptions", {})
        if not subscriptions:
            continue

        last_links: Dict[str, List[str]] = state.get("last_links", {})
        updated = False

        for section in ALL_SECTIONS:
            entries    = _read_entries(_get_file(section))
            known      = set(last_links.get(section, []))
            new_items  = [
                e for e in entries
                if (e.get("link") or "").strip()
                and (e.get("link") or "").strip() not in known
            ]

            if not last_links.get(section):
                known.update((e.get("link") or "").strip() for e in entries if e.get("link"))
                last_links[section] = list(known)[-500:]
                updated = True
                continue

            if not new_items:
                continue

            for e in new_items:
                if e.get("link"):
                    known.add(e["link"].strip())
            last_links[section] = list(known)[-500:]
            updated = True

            label = SECTION_LABELS[section]
            for cid_str, user_sections in subscriptions.items():
                if section not in user_sections:
                    continue
                try:
                    cid = int(cid_str)
                except ValueError:
                    continue
                for e in new_items:
                    try:
                        await bot.send_message(cid, _fmt_entry(e, prefix=f"🆕 {label}"))
                    except Exception:
                        pass

        if updated:
            state["last_links"] = last_links
            _save_state(state)


# ---------------------------------------------------------------------------
# Запуск
# ---------------------------------------------------------------------------

async def main() -> None:
    token = get_telegram_bot_token()
    if not token:
        raise RuntimeError("Укажите [telegram]/bot_token в config.ini")
    bot = Bot(token=token, parse_mode=None)
    dp  = Dispatcher()

    dp.message.register(cmd_start,  CommandStart())
    dp.message.register(cmd_update, Command(commands={"update"}))
    dp.message.register(handle_message, F.text)

    asyncio.create_task(_poll(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())