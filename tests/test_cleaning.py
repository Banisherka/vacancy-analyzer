from pathlib import Path

import pandas as pd
import pytest

from vacancy_analyzer.cleaning import Vacancy, iter_cleaned_rows
from vacancy_analyzer.reader import read_vacancies


def test_deduplication_priority_and_missing_keys() -> None:
    table = pd.DataFrame([
        {"city": "Москва", "id": "1", "url": "same"},
        {"title": " A ", "city": " Москва ", "id": "1", "url": "same"},
        {"title": "B", "city": "Москва", "id": "2", "url": "same"},
        {"title": "C", "city": "Москва", "id": "1"},
        {"title": "D", "city": "Москва", "id": "1"},
        {"title": "E", "city": "Москва"},
        {"title": "F", "city": "Москва"},
        {"title": "G"},
    ])
    rows = list(iter_cleaned_rows(table))
    assert [row.title if isinstance(row, Vacancy) else row for row in rows] == [
        "missing_title", "A", "duplicate", "C", "duplicate", "E", "F", "missing_city",
    ]


@pytest.mark.parametrize(("lower", "upper", "currency", "amount", "issue"), [
    ("150\u00a0000", "220000", "rub", 185000, None),
    (None, 120000, "RUB", 120000, None),
    (None, None, "RUB", None, "missing_salary"),
    (200000, 100000, "RUB", None, "invalid_salary"),
    ("inf", None, "RUB", None, "invalid_salary"),
    ("bad", 120000, "RUB", None, "invalid_salary"),
    (100, None, "USD", None, "non_rub_salary"),
    # Перевёрнутый диапазон в чужой валюте: причина — именно валюта.
    (200000, 100000, "USD", None, "non_rub_salary"),
])
def test_salary_and_skills(
    lower: str | int | None, upper: str | int | None, currency: str,
    amount: int | None, issue: str | None,
) -> None:
    table = pd.DataFrame([{"title": "Dev", "city": "Казань", "salary_from": lower,
                          "salary_to": upper, "currency": currency, "skills": " SQL;sql; Python;; "}])
    row = next(iter_cleaned_rows(table))
    assert isinstance(row, Vacancy)
    assert (row.salary, row.salary_issue, row.skills) == (amount, issue, ("python", "sql"))


@pytest.mark.parametrize("text", ["150_000", "1e5", "15 00", "1e-5"])
def test_rejects_invalid_salary_text_from_csv(tmp_path: Path, text: str) -> None:
    path = tmp_path / "vacancies.csv"
    path.write_text(f"title,city,salary_from,currency\nDev,Kazan,{text},RUB\n", encoding="utf-8")

    row = next(iter_cleaned_rows(read_vacancies(path)))

    assert isinstance(row, Vacancy)
    assert (row.salary, row.salary_issue) == (None, "invalid_salary")
