# -*- coding: utf-8 -*-
"""
Единый запуск: за один раз получает данные со всех источников ЦБ РФ и ФНС.

ЦБ РФ:
  1) Страница официального опубликования нормативных актов (na_vr)
  2) RSS проектов нормативных актов (project)
  3) Страница правовых актов (na)

ФНС:
  4) Письма ФНС (обязательные для применения)
  5) Нормативные правовые акты ФНС
  6) Документы ФНС
"""
from main import main as run_navr
from project_main import main as run_project
from na_main import main as run_na
from fns_runner import run_fns_letters, run_fns_normativ, run_fns_docs
from pravo_runner import (
    run_pravo_president, run_pravo_government, run_pravo_cbr,
    run_pravo_fas, run_pravo_rkn, run_pravo_rospotreb,
)

_STEPS = [
    ("1/12  ЦБ: Нормативные акты (na_vr)",                run_navr),
    ("2/12  ЦБ: Проекты нормативных актов (project)",     run_project),
    ("3/12  ЦБ: Правовые акты (na)",                      run_na),
    ("4/12  ФНС: Письма (обязательные)",                  run_fns_letters),
    ("5/12  ФНС: Нормативные правовые акты",              run_fns_normativ),
    ("6/12  ФНС: Документы",                              run_fns_docs),
    ("7/12  Pravo: Президент РФ",                         run_pravo_president),
    ("8/12  Pravo: Правительство РФ",                     run_pravo_government),
    ("9/12  Pravo: Банк России",                          run_pravo_cbr),
    ("10/12 Pravo: ФАС России",                           run_pravo_fas),
    ("11/12 Pravo: Роскомнадзор",                         run_pravo_rkn),
    ("12/12 Pravo: Роспотребнадзор",                      run_pravo_rospotreb),
]


def main():
    for label, fn in _STEPS:
        print("=" * 60)
        print(label)
        print("=" * 60)
        fn()
        print()
    print("Готово. Данные со всех источников обновлены.")


if __name__ == "__main__":
    main()