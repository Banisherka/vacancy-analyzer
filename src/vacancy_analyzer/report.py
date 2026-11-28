"""Агрегация очищенных вакансий и диагностика пропусков."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

import pandas as pd

from .cleaning import RejectedRow, SalaryIssue, Vacancy


@dataclass(frozen=True)
class CityStats:
    city: str
    vacancies: int
    median_salary: float | None


@dataclass(frozen=True)
class Report:
    total: int
    accepted: int
    cities: list[CityStats]
    top_skills: list[tuple[str, int]]
    rejected: dict[RejectedRow, int]
    salary_issues: dict[SalaryIssue, int]


def build_report(rows: Iterable[Vacancy | RejectedRow], top: int = 10) -> Report:
    """Пройти генератор один раз и построить отчёт."""
    if top < 1:
        raise ValueError("Размер топа должен быть положительным.")

    rejected: dict[RejectedRow, int] = {"missing_title": 0, "missing_city": 0, "duplicate": 0}
    salary_issues: dict[SalaryIssue, int] = {
        "missing_salary": 0, "invalid_salary": 0, "non_rub_salary": 0,
    }
    city_rows: list[tuple[str, str, float | None]] = []
    skills: Counter[str] = Counter()

    for row in rows:
        if isinstance(row, Vacancy):
            city_rows.append((row.city.casefold(), row.city, row.salary))
            skills.update(row.skills)
            if row.salary_issue is not None:
                salary_issues[row.salary_issue] += 1
        else:
            rejected[row] += 1

    cities = _summarize_cities(city_rows)
    ranking = sorted(skills.items(), key=lambda item: (-item[1], item[0]))[:top]
    return Report(len(city_rows) + sum(rejected.values()), len(city_rows), cities, ranking,
                  rejected, salary_issues)


def _summarize_cities(rows: list[tuple[str, str, float | None]]) -> list[CityStats]:
    if not rows:
        return []

    table = pd.DataFrame(rows, columns=["city_key", "city", "salary"])
    table["salary"] = table["salary"].astype("float64")
    groups = table.groupby("city_key", sort=True)
    summary = groups.agg(city=("city", "first"), median=("salary", "median"))
    summary["count"] = groups.size()
    summary = summary.sort_values("count", ascending=False, kind="stable")
    return [
        CityStats(str(city), int(count), None if pd.isna(median) else float(median))
        for city, median, count in summary.itertuples(index=False, name=None)
    ]
