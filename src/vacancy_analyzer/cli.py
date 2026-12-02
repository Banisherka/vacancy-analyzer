"""Команда для чтения файла и вывода отчёта."""

import argparse
import sys
from collections.abc import Sequence
from io import TextIOWrapper
from pathlib import Path

from .cleaning import iter_cleaned_rows
from .exceptions import VacancyInputError
from .reader import read_vacancies
from .report import Report, build_report


def _positive_int(text: str) -> int:
    if not (text.isascii() and text.isdecimal()):
        raise argparse.ArgumentTypeError("Укажите целое положительное число.")
    try:
        number = int(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Укажите целое положительное число.") from error
    if number < 1:
        raise argparse.ArgumentTypeError("Укажите целое положительное число.")
    return number


def _print_report(report: Report) -> None:
    print(f"Строк прочитано: {report.total}; вакансий принято: {report.accepted}")
    print(f"Пропущено: {sum(report.rejected.values())} "
          f"(нет названия: {report.rejected['missing_title']}, "
          f"нет города: {report.rejected['missing_city']}, дубли: {report.rejected['duplicate']})")
    print(f"Без зарплаты в расчёте: {sum(report.salary_issues.values())} "
          f"(не указана: {report.salary_issues['missing_salary']}, "
          f"некорректна: {report.salary_issues['invalid_salary']}, "
          f"валюта не RUB или не указана: {report.salary_issues['non_rub_salary']})")

    print("\nГорода (вакансии; медианная зарплата):")
    for row in report.cities:
        salary = (f"{row.median_salary:,.2f}".replace(",", " ") + " ₽"
                  if row.median_salary is not None else "нет данных")
        print(f"  {row.city}: {row.vacancies}; {salary}")
    if not report.cities:
        print("  Нет вакансий.")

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
    parser.add_argument("--top", type=_positive_int, default=10, help="число навыков в рейтинге")
    args = parser.parse_args(argv)

    try:
        table = read_vacancies(args.path)
    except VacancyInputError as error:
        print(f"Ошибка входных данных: {error}", file=sys.stderr)
        return 1

    _print_report(build_report(iter_cleaned_rows(table), top=args.top))
    return 0
