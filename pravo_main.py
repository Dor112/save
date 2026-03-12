# -*- coding: utf-8 -*-
"""
Точка входа: парсинг 6 разделов publication.pravo.gov.ru.
  python pravo_main.py
"""
from pravo_runner import (
    run_pravo_president, run_pravo_government, run_pravo_cbr,
    run_pravo_fas, run_pravo_rkn, run_pravo_rospotreb,
)

SECTIONS = [
    ("1/6 Президент РФ",        run_pravo_president),
    ("2/6 Правительство РФ",     run_pravo_government),
    ("3/6 Банк России",          run_pravo_cbr),
    ("4/6 ФАС России",           run_pravo_fas),
    ("5/6 Роскомнадзор",         run_pravo_rkn),
    ("6/6 Роспотребнадзор",      run_pravo_rospotreb),
]


def main():
    for label, fn in SECTIONS:
        print("=" * 60)
        print(label)
        print("=" * 60)
        fn()
        print()
    print("Готово. Данные pravo.gov.ru обновлены.")


if __name__ == "__main__":
    main()