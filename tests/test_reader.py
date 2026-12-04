"""Проверки загрузки и ошибок входных файлов."""

from pathlib import Path

import pandas as pd
import pytest

from vacancy_analyzer.exceptions import VacancyInputError
from vacancy_analyzer.reader import read_vacancies


def test_reads_csv_with_bom_and_keeps_text_id(tmp_path: Path) -> None:
    path = tmp_path / "vacancies.CSV"
    path.write_text("id,title,city,note\n001,Аналитик,Москва,NA\n", encoding="utf-8-sig")

    table = read_vacancies(str(path))

    assert table.to_dict(orient="records") == [
        {"id": "001", "title": "Аналитик", "city": "Москва", "note": "NA"},
    ]


def test_csv_with_headers_only_is_valid(tmp_path: Path) -> None:
    path = tmp_path / "empty_table.csv"
    path.write_text("title,city\n", encoding="utf-8")

    table = read_vacancies(path)

    assert table.empty
    assert list(table.columns) == ["title", "city"]


def test_reads_only_first_xlsx_sheet(tmp_path: Path) -> None:
    path = tmp_path / "vacancies.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame({"id": ["001"], "title": ["Инженер"], "city": ["Казань"]}).to_excel(
            writer, sheet_name="Вакансии", index=False,
        )
        pd.DataFrame({"note": ["Не читаем"]}).to_excel(writer, sheet_name="Заметки", index=False)

    table = read_vacancies(path)

    assert table.to_dict(orient="records") == [
        {"id": "001", "title": "Инженер", "city": "Казань"},
    ]
    path.unlink()  # В Windows это также проверяет, что книга не осталась открытой.


def test_reports_missing_columns_in_schema_order(tmp_path: Path) -> None:
    path = tmp_path / "vacancies.csv"
    path.write_text("id,notes\n1,text\n", encoding="utf-8")

    with pytest.raises(VacancyInputError, match="обязательные колонки: title, city"):
        read_vacancies(path)


def test_xlsx_with_headers_only_is_valid(tmp_path: Path) -> None:
    path = tmp_path / "vacancies.xlsx"
    pd.DataFrame(columns=["title", "city"]).to_excel(path, engine="openpyxl", index=False)

    table = read_vacancies(path)

    assert table.empty
    assert list(table.columns) == ["title", "city"]


def test_rejects_missing_column_in_xlsx(tmp_path: Path) -> None:
    path = tmp_path / "vacancies.xlsx"
    pd.DataFrame({"title": ["Инженер"]}).to_excel(path, engine="openpyxl", index=False)

    with pytest.raises(VacancyInputError, match="обязательные колонки: city"):
        read_vacancies(path)
    path.unlink()


@pytest.mark.parametrize(
    ("name", "contents", "message"),
    [
        ("empty.csv", b"", "не содержит заголовков"),
        ("encoding.csv", b"title,city\n\xff,Moscow\n", "UTF-8"),
        ("broken.csv", b'title,city\n"unclosed,Moscow\n', "разобрать CSV"),
        ("extra.csv", b"title,city\nrole,Moscow,extra\n", "число полей CSV"),
        ("semicolon.csv", b"title;city\nrole;Moscow\n", "обязательные колонки: title, city"),
        ("broken.xlsx", b"not an Excel file", "разобрать XLSX"),
    ],
)
def test_rejects_invalid_files(tmp_path: Path, name: str, contents: bytes, message: str) -> None:
    path = tmp_path / name
    path.write_bytes(contents)

    with pytest.raises(VacancyInputError, match=message):
        read_vacancies(path)


def test_reports_missing_file_and_keeps_cause(tmp_path: Path) -> None:
    with pytest.raises(VacancyInputError, match="не удалось открыть файл") as caught:
        read_vacancies(tmp_path / "missing.csv")

    assert isinstance(caught.value.__cause__, FileNotFoundError)


def test_rejects_unsupported_extension(tmp_path: Path) -> None:
    with pytest.raises(VacancyInputError, match="только CSV и XLSX"):
        read_vacancies(tmp_path / "vacancies.xls")


def test_display_name_replaces_path_in_messages(tmp_path: Path) -> None:
    path = tmp_path / "upload.csv"
    path.write_text("id,notes\n1,text\n", encoding="utf-8")

    with pytest.raises(VacancyInputError) as caught:
        read_vacancies(path, display_name="мои вакансии.csv")

    assert "мои вакансии.csv" in str(caught.value)
    assert "upload.csv" not in str(caught.value)
