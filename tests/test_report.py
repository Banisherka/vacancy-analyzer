from pathlib import Path

import pandas as pd

from vacancy_analyzer.cleaning import RejectedRow, iter_cleaned_rows
from vacancy_analyzer.reader import read_vacancies
from vacancy_analyzer.report import CityStats, build_report


def test_report_on_example() -> None:
    source = Path(__file__).resolve().parents[1] / "data" / "example_vacancies.csv"
    report = build_report(iter_cleaned_rows(read_vacancies(source)), top=2)
    assert (report.total, report.accepted, report.rejected["duplicate"]) == (6, 5, 1)
    assert report.cities[0] == CityStats("Москва", 2, 185000)
    assert report.top_skills == [("python", 5), ("sql", 4)]
    assert report.salary_issues["missing_salary"] == 1


def test_counts_rows_without_id_and_sorts_skill_ties() -> None:
    table = pd.DataFrame([
        {"title": "A", "city": "Москва", "skills": "SQL;sql;Git", "salary_from": 100, "currency": "RUB"},
        {"title": "B", "city": "МОСКВА", "salary_from": 300, "currency": "RUB"},
        {"title": "C", "city": "Казань", "salary_from": 400, "currency": "USD"},
        {"title": "D", "city": "МОСКВА"},
    ])
    report = build_report(iter_cleaned_rows(table))
    assert report.cities == [CityStats("Москва", 3, 200), CityStats("Казань", 1, None)]
    assert report.top_skills == [("git", 1), ("sql", 1)]
    assert report.salary_issues == {"missing_salary": 1, "invalid_salary": 0, "non_rub_salary": 1}


def test_report_when_all_rows_are_rejected() -> None:
    rows: list[RejectedRow] = ["missing_city", "missing_title"]
    report = build_report(iter(rows))
    assert (report.total, report.accepted, report.cities, report.top_skills) == (2, 0, [], [])
    assert sum(report.rejected.values()) == 2
