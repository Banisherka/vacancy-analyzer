import os
import subprocess
import sys
from pathlib import Path
from sysconfig import get_path

import pytest

EXAMPLE = Path(__file__).resolve().parents[1] / "data" / "example_vacancies.csv"


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "vacancy_analyzer", *args],
        encoding="utf-8", capture_output=True, check=False, timeout=20,
    )


def test_cli_prints_default_report() -> None:
    result = _run_cli(str(EXAMPLE), "--top", "1")
    assert result.returncode == 0
    assert "вакансий принято: 5; после фильтров: 5" in result.stdout
    assert "Москва: 2; 185 000.00 ₽" in result.stdout
    assert "python: 5" in result.stdout
    assert "sql:" not in result.stdout
    assert not result.stderr


def test_cli_builds_custom_statistics() -> None:
    result = _run_cli(
        str(EXAMPLE), "--group-by", "company", "--metric", "count", "--city", "Москва",
    )
    assert result.returncode == 0
    assert "Группировка: компания; показатель: количество вакансий" in result.stdout
    assert "после фильтров: 2" in result.stdout
    assert "ООО Ромашка: 2" in result.stdout
    assert " ₽" not in result.stdout.split("Группировка:")[1].split("Топ навыков")[0]


def test_cli_sorts_by_metric() -> None:
    result = _run_cli(str(EXAMPLE), "--metric", "max", "--sort", "value", "--limit", "1")
    lines = result.stdout.splitlines()
    header = next(index for index, line in enumerate(lines) if line.startswith("Группировка:"))
    assert "сортировка: по показателю" in lines[header]
    assert lines[header + 1].startswith("  Новосибирск: 1; 215 000.00 ₽")


def test_cli_reports_missing_file(tmp_path: Path) -> None:
    result = _run_cli(str(tmp_path / "missing.csv"))
    assert result.returncode == 1
    assert "Ошибка входных данных" in result.stderr
    assert "Traceback" not in result.stderr
    assert not result.stdout


def test_installed_command_writes_redirected_report_in_utf8(tmp_path: Path) -> None:
    name = "vacancy-analyzer.exe" if os.name == "nt" else "vacancy-analyzer"
    command = Path(get_path("scripts")) / name
    target = tmp_path / "report.txt"
    with target.open("wb") as output:
        result = subprocess.run(
            [str(command), str(EXAMPLE)], stdout=output, stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONIOENCODING": "cp1251", "PYTHONUTF8": "0"},
            check=False, timeout=20,
        )

    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    assert "Москва: 2; 185 000.00 ₽" in target.read_text(encoding="utf-8")


@pytest.mark.parametrize(("option", "value"), [
    ("--top", "0"), ("--top", "abc"), ("--top", "1_0"),
    ("--limit", "0"), ("--group-by", "salary"), ("--metric", "sum"),
    ("--sort", "name"), ("--salary-min", "-5"), ("--salary-min", "1e5"),
])
def test_cli_rejects_invalid_arguments(option: str, value: str) -> None:
    result = _run_cli(str(EXAMPLE), option, value)
    assert result.returncode == 2
    assert option in result.stderr


def test_cli_rejects_reversed_salary_range() -> None:
    result = _run_cli(str(EXAMPLE), "--salary-min", "200000", "--salary-max", "100000")
    assert result.returncode == 2
    assert "не может быть больше" in result.stderr
