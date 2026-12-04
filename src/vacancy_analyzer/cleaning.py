"""Нормализация строк и удаление повторных публикаций."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from math import isfinite
from typing import Any, Literal

import pandas as pd

SalaryIssue = Literal["missing_salary", "invalid_salary", "non_rub_salary"]
RejectedRow = Literal["missing_title", "missing_city", "duplicate"]
_COLUMNS = ("title", "city", "company", "url", "id", "salary_from", "salary_to",
            "currency", "skills")
_DECIMAL_AMOUNT = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:\s[0-9]{3})+)(?:\.[0-9]+)?")


@dataclass(frozen=True)
class Vacancy:
    title: str
    city: str
    company: str
    currency: str
    salary: float | None
    skills: tuple[str, ...]
    salary_issue: SalaryIssue | None


def _text(value: Any) -> str:
    # Типы отдельных ячеек pandas заранее не известны.
    return "" if pd.isna(value) else str(value).strip()


def _salary(lower: Any, upper: Any, currency: str) -> tuple[float | None, SalaryIssue | None]:
    amounts: list[float] = []
    for bound in (lower, upper):
        text = _text(bound)
        if not text:
            continue
        if isinstance(bound, (int, float)) and not isinstance(bound, bool):
            amount = float(bound)
        elif _DECIMAL_AMOUNT.fullmatch(text):
            amount = float("".join(text.split()))
        else:
            return None, "invalid_salary"
        if not isfinite(amount) or amount <= 0:
            return None, "invalid_salary"
        amounts.append(amount)

    if not amounts:
        return None, "missing_salary"
    if currency.upper() != "RUB":
        return None, "non_rub_salary"
    if amounts[0] > amounts[-1]:
        return None, "invalid_salary"
    return (amounts[0] if len(amounts) == 1 else sum(amount / 2 for amount in amounts)), None


def iter_cleaned_rows(table: pd.DataFrame) -> Iterator[Vacancy | RejectedRow]:
    """Выдать вакансию или причину пропуска для каждой строки загрузчика."""
    seen: set[tuple[str, str]] = set()
    fields = table.reindex(columns=list(_COLUMNS))
    for row in fields.itertuples(index=False, name=None):
        raw_title, raw_city, raw_company, raw_url, raw_id, lower, upper, raw_currency, skills_cell = row
        title, city, company, url, vacancy_id, currency, raw_skills = map(
            _text, (raw_title, raw_city, raw_company, raw_url, raw_id, raw_currency, skills_cell),
        )
        title = " ".join(title.split())
        city = " ".join(city.split())
        company = " ".join(company.split())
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
        yield Vacancy(title, city, company, currency.upper(), salary, tuple(sorted(skills)), issue)
