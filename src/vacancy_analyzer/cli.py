"""Команда для чтения файла и настраиваемого отчёта."""

import argparse
import re
import sys
from collections.abc import Sequence
from io import TextIOWrapper
from pathlib import Path

from .cleaning import iter_cleaned_rows
from .exceptions import VacancyInputError
from .reader import read_vacancies
from .report import (
    GROUP_BY_CHOICES, GROUP_LABELS, METRIC_CHOICES, METRIC_LABELS,
    SORT_CHOICES, SORT_LABELS,
    Filters, Report, ReportSettings, build_report,
)

_AMOUNT = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def _positive_int(text: str) -> int:
    if not (text.isascii() and text.isdecimal()):
        raise argparse.ArgumentTypeError("Укажите целое положительное число.")
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("Укажите целое положительное число.")
    return number


def _amount(text: str) -> float:
    if not _AMOUNT.fullmatch(text):
        raise argparse.ArgumentTypeError("Укажите неотрицательное число, например 120000.")
    return float(text)


def _money(value: float) -> str:
    return f"{value:,.2f}".replace(",", " ") + " ₽"


def _describe_filters(filters: Filters) -> str:
    parts = []
    if filters.city:
        parts.append(f"город = {filters.city}")
    if filters.company:
        parts.append(f"компания = {filters.company}")
    if filters.skill:
        parts.append(f"навык = {filters.skill}")
    if filters.salary_min is not None:
        parts.append(f"зарплата от {_money(filters.salary_min)}")
    if filters.salary_max is not None:
        parts.append(f"зарплата до {_money(filters.salary_max)}")
    return "; ".join(parts)


def _print_report(report: Report) -> None:
    settings = report.settings
    print(f"Строк прочитано: {report.total}; вакансий принято: {report.accepted}; "
          f"после фильтров: {report.matched}")
    print(f"Пропущено: {sum(report.rejected.values())} "
          f"(нет названия: {report.rejected['missing_title']}, "
          f"нет города: {report.rejected['missing_city']}, дубли: {report.rejected['duplicate']})")
    print(f"Без зарплаты в расчёте: {sum(report.salary_issues.values())} "
          f"(не указана: {report.salary_issues['missing_salary']}, "
          f"некорректна: {report.salary_issues['invalid_salary']}, "
          f"валюта не RUB или не указана: {report.salary_issues['non_rub_salary']})")
    if not settings.filters.is_empty():
        print(f"Фильтры: {_describe_filters(settings.filters)}")

    shown = f"показаны {len(report.groups)} из {report.group_total}"
    print(f"\nГруппировка: {GROUP_LABELS[settings.group_by]}; "
          f"показатель: {METRIC_LABELS[settings.metric]}; "
          f"сортировка: {SORT_LABELS[settings.sort]} ({shown})")
    for row in report.groups:
        if row.value is None:
            print(f"  {row.key}: {row.vacancies}")
        else:
            print(f"  {row.key}: {row.vacancies}; {_money(row.value)}")
    if not report.groups:
        print("  Нет вакансий под заданные условия.")

    print("\nТоп навыков:")
    for skill, count in report.top_skills:
        print(f"  {skill}: {count}")
    if not report.top_skills:
        print("  Нет данных.")


def main(argv: Sequence[str] | None = None) -> int:
    # При перенаправлении Windows может выбрать кодировку без символа ₽.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = argparse.ArgumentParser(description="Анализ вакансий из файла CSV или XLSX.")
    parser.add_argument("path", type=Path, help="путь к выгрузке вакансий")
    parser.add_argument("--group-by", choices=GROUP_BY_CHOICES, default="city",
                        help="разрез статистики: город, компания или валюта")
    parser.add_argument("--metric", choices=METRIC_CHOICES, default="median",
                        help="показатель внутри разреза")
    parser.add_argument("--sort", choices=SORT_CHOICES, default="count",
                        help="сортировка строк: по числу вакансий или по показателю")
    parser.add_argument("--city", help="оставить только этот город")
    parser.add_argument("--company", help="оставить только эту компанию")
    parser.add_argument("--skill", help="оставить вакансии с этим навыком")
    parser.add_argument("--salary-min", type=_amount, help="нижняя граница зарплаты")
    parser.add_argument("--salary-max", type=_amount, help="верхняя граница зарплаты")
    parser.add_argument("--top", type=_positive_int, default=10, help="число навыков в рейтинге")
    parser.add_argument("--limit", type=_positive_int, default=20, help="число строк группировки")
    args = parser.parse_args(argv)

    try:
        settings = ReportSettings(
            group_by=args.group_by,
            metric=args.metric,
            sort=args.sort,
            top=args.top,
            limit=args.limit,
            filters=Filters(
                city=args.city,
                company=args.company,
                skill=args.skill,
                salary_min=args.salary_min,
                salary_max=args.salary_max,
            ),
        )
    except ValueError as error:
        parser.error(str(error))

    try:
        table = read_vacancies(args.path)
    except VacancyInputError as error:
        print(f"Ошибка входных данных: {error}", file=sys.stderr)
        return 1

    _print_report(build_report(iter_cleaned_rows(table), settings))
    return 0
