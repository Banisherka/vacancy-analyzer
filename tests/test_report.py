"""Проверки настраиваемой агрегации."""

from pathlib import Path

import pytest

from vacancy_analyzer.cleaning import iter_cleaned_rows
from vacancy_analyzer.reader import read_vacancies
from vacancy_analyzer.report import Filters, GroupStat, Report, ReportSettings, build_report

EXAMPLE = Path(__file__).resolve().parents[1] / "data" / "example_vacancies.csv"


def _report(settings: ReportSettings | None = None) -> Report:
    return build_report(iter_cleaned_rows(read_vacancies(EXAMPLE)), settings)


def test_default_report_counts_and_median() -> None:
    report = _report()
    assert (report.total, report.accepted, report.matched) == (6, 5, 5)
    assert report.groups[0] == GroupStat("Москва", 2, 185000.0)
    assert report.group_total == 4
    assert report.top_skills[:2] == [("python", 5), ("sql", 4)]
    assert report.rejected["duplicate"] == 1


def test_group_by_company_and_currency() -> None:
    by_company = _report(ReportSettings(group_by="company", metric="count"))
    assert by_company.groups[0] == GroupStat("ООО Ромашка", 2, None)
    assert by_company.group_total == 4

    by_currency = _report(ReportSettings(group_by="currency", metric="count"))
    assert by_currency.groups == [GroupStat("RUB", 5, None)]


@pytest.mark.parametrize(("metric", "expected"), [
    ("median", 170000.0),
    ("mean", 173750.0),
    ("min", 140000.0),
    ("max", 215000.0),
])
def test_metric_changes_the_value(metric: str, expected: float) -> None:
    report = _report(ReportSettings(group_by="currency", metric=metric))  # type: ignore[arg-type]
    assert report.groups == [GroupStat("RUB", 5, expected)]


def test_city_filter_is_case_insensitive() -> None:
    report = _report(ReportSettings(filters=Filters(city="мОсКвА")))
    assert report.accepted == 5
    assert report.matched == 2
    assert report.groups == [GroupStat("Москва", 2, 185000.0)]
    assert report.top_skills[0] == ("python", 2)


def test_skill_and_salary_filters() -> None:
    by_skill = _report(ReportSettings(filters=Filters(skill="PYTHON")))
    assert by_skill.matched == 5

    by_salary = _report(ReportSettings(filters=Filters(salary_min=200000)))
    assert by_salary.matched == 1
    assert by_salary.groups == [GroupStat("Новосибирск", 1, 215000.0)]

    # Вакансия без зарплаты не проходит денежный фильтр.
    upper = _report(ReportSettings(filters=Filters(salary_max=150000)))
    assert upper.matched == 1


def test_company_filter_and_empty_result() -> None:
    romashka = _report(ReportSettings(group_by="company", filters=Filters(company="ооо ромашка")))
    assert romashka.matched == 2
    assert romashka.groups == [GroupStat("ООО Ромашка", 2, 185000.0)]

    empty = _report(ReportSettings(filters=Filters(city="Самара")))
    assert (empty.matched, empty.groups, empty.top_skills) == (0, [], [])


def test_sorting_and_limit() -> None:
    by_count = _report(ReportSettings(metric="median"))
    by_value = _report(ReportSettings(metric="median", sort="value"))
    assert by_count.groups[0].key == "Москва"
    assert by_value.groups[0].key == "Новосибирск"

    limited = _report(ReportSettings(limit=2))
    assert len(limited.groups) == 2
    assert limited.group_total == 4


def test_currency_group_keeps_non_rub_issues() -> None:
    source = Path(__file__).resolve().parents[1] / "data" / "test_vacancies.csv"
    report = build_report(
        iter_cleaned_rows(read_vacancies(source)), ReportSettings(group_by="currency", metric="count"),
    )
    assert [(group.key, group.vacancies) for group in report.groups] == [
        ("RUB", 11), ("USD", 1), ("не указана", 1),
    ]
    assert all(group.value is None for group in report.groups)
    assert report.salary_issues == {
        "missing_salary": 1, "invalid_salary": 2, "non_rub_salary": 2,
    }


def test_count_metric_works_with_value_sort() -> None:
    report = _report(ReportSettings(metric="count", sort="value"))
    assert report.groups[0] == GroupStat("Москва", 2, None)


@pytest.mark.parametrize(("low", "high"), [(200000, 100000), (1, 0)])
def test_salary_range_order_is_validated(low: int, high: int) -> None:
    with pytest.raises(ValueError, match="не может быть больше"):
        Filters(salary_min=float(low), salary_max=float(high))


@pytest.mark.parametrize("kwargs", [
    {"group_by": "salary"},
    {"metric": "sum"},
    {"sort": "name"},
    {"top": 0},
    {"limit": 0},
    {"top": 1.5},
    {"top": True},
    {"limit": "20"},
])
def test_invalid_settings_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ReportSettings(**kwargs)  # type: ignore[arg-type]
