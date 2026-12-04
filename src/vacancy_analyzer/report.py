"""Настраиваемая агрегация очищенных вакансий и диагностика пропусков."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal, get_args

import pandas as pd

from .cleaning import RejectedRow, SalaryIssue, Vacancy

GroupBy = Literal["city", "company", "currency"]
Metric = Literal["count", "median", "mean", "min", "max"]
SortBy = Literal["count", "value"]

GROUP_BY_CHOICES: tuple[GroupBy, ...] = get_args(GroupBy)
METRIC_CHOICES: tuple[Metric, ...] = get_args(Metric)
SORT_CHOICES: tuple[SortBy, ...] = get_args(SortBy)
SORT_LABELS: dict[SortBy, str] = {
    "count": "по числу вакансий",
    "value": "по показателю",
}
GROUP_LABELS: dict[GroupBy, str] = {
    "city": "город",
    "company": "компания",
    "currency": "валюта",
}
GROUP_PLURALS: dict[GroupBy, str] = {
    "city": "Города",
    "company": "Компании",
    "currency": "Валюты",
}
METRIC_LABELS: dict[Metric, str] = {
    "count": "количество вакансий",
    "median": "медиана зарплаты",
    "mean": "средняя зарплата",
    "min": "минимальная зарплата",
    "max": "максимальная зарплата",
}
_EMPTY_GROUP = {"city": "не указан", "company": "не указана", "currency": "не указана"}


@dataclass(frozen=True)
class Filters:
    """Условия отбора вакансий до агрегации."""

    city: str | None = None
    company: str | None = None
    skill: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None

    def __post_init__(self) -> None:
        if (self.salary_min is not None and self.salary_max is not None
                and self.salary_min > self.salary_max):
            raise ValueError("Зарплата «от» не может быть больше зарплаты «до».")

    def matches(self, vacancy: Vacancy) -> bool:
        if self.city and vacancy.city.casefold() != self.city.casefold():
            return False
        if self.company and vacancy.company.casefold() != self.company.casefold():
            return False
        if self.skill and self.skill.casefold() not in vacancy.skills:
            return False
        if self.salary_min is not None or self.salary_max is not None:
            if vacancy.salary is None:
                return False
            if self.salary_min is not None and vacancy.salary < self.salary_min:
                return False
            if self.salary_max is not None and vacancy.salary > self.salary_max:
                return False
        return True

    def is_empty(self) -> bool:
        return not any((self.city, self.company, self.skill,
                        self.salary_min is not None, self.salary_max is not None))


@dataclass(frozen=True)
class ReportSettings:
    """Что именно считать: разрез, показатель, размеры списков и фильтры."""

    group_by: GroupBy = "city"
    metric: Metric = "median"
    sort: SortBy = "count"
    top: int = 10
    limit: int = 20
    filters: Filters = field(default_factory=Filters)

    def __post_init__(self) -> None:
        if self.group_by not in GROUP_BY_CHOICES:
            raise ValueError(f"Неизвестный разрез: {self.group_by}.")
        if self.metric not in METRIC_CHOICES:
            raise ValueError(f"Неизвестный показатель: {self.metric}.")
        if self.sort not in SORT_CHOICES:
            raise ValueError(f"Неизвестная сортировка: {self.sort}.")
        if isinstance(self.top, bool) or not isinstance(self.top, int):
            raise ValueError("Размер топа должен быть целым числом.")
        if isinstance(self.limit, bool) or not isinstance(self.limit, int):
            raise ValueError("Число строк группировки должно быть целым числом.")
        if self.top < 1:
            raise ValueError("Размер топа навыков должен быть положительным.")
        if self.limit < 1:
            raise ValueError("Число строк группировки должно быть положительным.")


@dataclass(frozen=True)
class GroupStat:
    key: str
    vacancies: int
    value: float | None


@dataclass(frozen=True)
class Report:
    total: int
    accepted: int
    matched: int
    settings: ReportSettings
    groups: list[GroupStat]
    group_total: int
    top_skills: list[tuple[str, int]]
    rejected: dict[RejectedRow, int]
    salary_issues: dict[SalaryIssue, int]


def build_report(
    rows: Iterable[Vacancy | RejectedRow], settings: ReportSettings | None = None,
) -> Report:
    """Пройти генератор один раз, отобрать вакансии и посчитать заданные показатели."""
    settings = settings or ReportSettings()
    rejected: dict[RejectedRow, int] = {"missing_title": 0, "missing_city": 0, "duplicate": 0}
    salary_issues: dict[SalaryIssue, int] = {
        "missing_salary": 0, "invalid_salary": 0, "non_rub_salary": 0,
    }
    vacancies: list[Vacancy] = []

    for row in rows:
        if isinstance(row, Vacancy):
            vacancies.append(row)
            if row.salary_issue is not None:
                salary_issues[row.salary_issue] += 1
        else:
            rejected[row] += 1

    matched = [vacancy for vacancy in vacancies if settings.filters.matches(vacancy)]
    groups = _group(matched, settings)
    skills: Counter[str] = Counter(skill for vacancy in matched for skill in vacancy.skills)
    ranking = sorted(skills.items(), key=lambda item: (-item[1], item[0]))[: settings.top]
    return Report(
        total=len(vacancies) + sum(rejected.values()),
        accepted=len(vacancies),
        matched=len(matched),
        settings=settings,
        groups=groups[: settings.limit],
        group_total=len(groups),
        top_skills=ranking,
        rejected=rejected,
        salary_issues=salary_issues,
    )


def _group(vacancies: list[Vacancy], settings: ReportSettings) -> list[GroupStat]:
    if not vacancies:
        return []

    rows = []
    for vacancy in vacancies:
        text = getattr(vacancy, settings.group_by) or _EMPTY_GROUP[settings.group_by]
        rows.append((text.casefold(), text, vacancy.salary))

    table = pd.DataFrame(rows, columns=["key", "display", "salary"])
    table["salary"] = table["salary"].astype("float64")
    grouped = table.groupby("key", sort=True)
    summary = grouped.agg(display=("display", "first"))
    summary["vacancies"] = grouped.size()
    summary["value"] = _metric_values(table, settings.metric)
    summary = summary.reset_index()

    if settings.sort == "value":
        summary = summary.sort_values(
            ["value", "vacancies", "key"], ascending=[False, False, True],
            na_position="last", kind="stable",
        )
    else:
        summary = summary.sort_values(
            ["vacancies", "value", "key"], ascending=[False, False, True],
            na_position="last", kind="stable",
        )
    return [
        GroupStat(str(display), int(count), None if pd.isna(value) else float(value))
        for display, count, value in summary[["display", "vacancies", "value"]].itertuples(
            index=False, name=None,
        )
    ]


def _metric_values(table: pd.DataFrame, metric: Metric) -> pd.Series:
    salaries = table.groupby("key")["salary"]
    if metric == "median":
        return salaries.median()
    if metric == "mean":
        return salaries.mean()
    if metric == "min":
        return salaries.min()
    if metric == "max":
        return salaries.max()
    return pd.Series(float("nan"), index=salaries.size().index, dtype="float64")
