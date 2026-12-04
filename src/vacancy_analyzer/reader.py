"""Чтение локальных выгрузок и проверка обязательных колонок."""

from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import pandas as pd

from .exceptions import VacancyInputError

_REQUIRED_COLUMNS = ("title", "city")
_COLUMN_TYPES = {"id": "string", "salary_from": "object", "salary_to": "object"}


def read_vacancies(path: str | Path, *, display_name: str | None = None) -> pd.DataFrame:
    """Загрузить CSV или первый лист XLSX. Строки не очищаются.

    ``display_name`` подставляется в сообщения об ошибках вместо пути. Это нужно
    веб-интерфейсу, который читает копию файла из временной папки.
    """
    source = Path(path)
    label = display_name or str(source)
    suffix = source.suffix.lower()
    if suffix not in {".csv", ".xlsx"}:
        raise VacancyInputError(f"«{label}»: поддерживаются только CSV и XLSX.")

    try:
        if suffix == ".csv":
            table = _read_csv(source, label)
        else:
            table = _read_xlsx(source, label)
    except OSError as error:
        raise VacancyInputError(f"«{label}»: не удалось открыть файл: {error}") from error

    missing = [column for column in _REQUIRED_COLUMNS if column not in table.columns]
    if missing:
        raise VacancyInputError(
            f"«{label}»: отсутствуют обязательные колонки: {', '.join(missing)}."
        )
    return table


def _read_csv(source: Path, label: str) -> pd.DataFrame:
    try:
        table = pd.read_csv(
            source, sep=",", encoding="utf-8-sig", dtype=_COLUMN_TYPES,
            keep_default_na=False, na_values=[""],
        )
    except UnicodeDecodeError as error:
        raise VacancyInputError(f"«{label}»: сохраните CSV в кодировке UTF-8.") from error
    except pd.errors.EmptyDataError as error:
        raise VacancyInputError(f"«{label}»: CSV не содержит заголовков.") from error
    except pd.errors.ParserError as error:
        raise VacancyInputError(f"«{label}»: не удалось разобрать CSV: {error}") from error

    # pandas может принять лишнее поле в первой записи за индекс вместо ошибки.
    if not isinstance(table.index, pd.RangeIndex):
        raise VacancyInputError(f"«{label}»: число полей CSV не соответствует заголовку.")
    return table


def _read_xlsx(source: Path, label: str) -> pd.DataFrame:
    try:
        # ExcelFile владеет открытой книгой; выход из with закрывает её и при сбое.
        with pd.ExcelFile(source, engine="openpyxl") as workbook:
            if not workbook.sheet_names:
                raise VacancyInputError(f"«{label}»: в книге XLSX нет листов.")
            return pd.read_excel(
                workbook, sheet_name=0, dtype=_COLUMN_TYPES,
                keep_default_na=False, na_values=[""],
            )
    except BadZipFile as error:
        raise VacancyInputError(
            f"«{label}»: не удалось разобрать XLSX. Проверьте формат файла и снимите пароль, если он задан."
        ) from error
    except (KeyError, ParseError, ValueError) as error:
        raise VacancyInputError(f"«{label}»: не удалось разобрать XLSX: {error}") from error
