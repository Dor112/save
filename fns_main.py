# -*- coding: utf-8 -*-
"""
Точка входа: парсинг трёх разделов ФНС России с получением текста каждого документа.
  python fns_main.py
"""
from fns_runner import run_fns_letters, run_fns_normativ, run_fns_docs


def main():
    print("=" * 60)
    print("1/3 Письма ФНС (обязательные для применения)")
    print("=" * 60)
    run_fns_letters()
    print()

    print("=" * 60)
    print("2/3 Нормативные правовые акты ФНС")
    print("=" * 60)
    run_fns_normativ()
    print()

    print("=" * 60)
    print("3/3 Документы ФНС")
    print("=" * 60)
    run_fns_docs()
    print()

    print("Готово. Данные ФНС обновлены.")


if __name__ == "__main__":
    main()