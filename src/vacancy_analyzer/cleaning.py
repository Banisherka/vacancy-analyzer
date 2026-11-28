"""Нормализация строк и удаление повторных публикаций."""

from collections.abc import Iterator
from dataclasses import dataclass
from math import isfinite
from typing import Any, Literal

import pandas as pd

SalaryIssue = Literal["missing_salary", "invalid_salary", "non_rub_salary"]
RejectedRow = Literal["missing_title", "missing_city", "duplicate"]
_COLUMNS = ("title", "city", "url", "id", "salary_from", "salary_to", "currency", "skills")


@dataclass(frozen=True)
class Vacancy:
    title: str
    city: str
    salary: float | None
    skills: tuple[str, ...]
    salary_issue: SalaryIssue | None


def _text(value: Any) -> str:
    # Типы отдельных ячеек pandas заранее не известны.
    return "" if pd.isna(value) else str(value).strip()


def _salary(lower: str, upper: str, currency: str) -> tuple[float | None, SalaryIssue | None]:
    if not lower and not upper:
        return None, "missing_salary"

    try:
        # split() также убирает неразрывные пробелы в «150 000».
        amounts = [float("".join(bound.split())) for bound in (lower, upper) if bound]
    except ValueError:
        return None, "invalid_salary"
    if any(not isfinite(amount) or amount <= 0 for amount in amounts) or amounts[0] > amounts[-1]:
        return None, "invalid_salary"
    if currency.upper() != "RUB":
        return None, "non_rub_salary"
    return (amounts[0] if len(amounts) == 1 else sum(amount / 2 for amount in amounts)), None


def iter_cleaned_rows(table: pd.DataFrame) -> Iterator[Vacancy | RejectedRow]:
    """Выдать вакансию или причину пропуска для каждой строки загрузчика."""
    seen: set[tuple[str, str]] = set()
    fields = table.reindex(columns=list(_COLUMNS))
    for row in fields.itertuples(index=False, name=None):
        title, city, url, vacancy_id, lower, upper, currency, raw_skills = map(_text, row)
        title = " ".join(title.split())
        city = " ".join(city.split())
        if not title:
            yield "missing_title"
            continue
        if not city:
            yield "missing_city"
            continue

        if url or vacancy_id:
            key = ("url", url) if url else ("id", vacancy_id)
            if key in seen:
                yield "duplicate"
                continue
            seen.add(key)

        skills = {skill for part in raw_skills.split(";") if (skill := part.strip().casefold())}
        salary, issue = _salary(lower, upper, currency)
        yield Vacancy(title, city, salary, tuple(sorted(skills)), issue)
