import subprocess
import sys
from pathlib import Path

import pytest


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "vacancy_analyzer", *args],
        encoding="utf-8", capture_output=True, check=False, timeout=20,
    )


def test_cli_prints_report() -> None:
    source = Path(__file__).resolve().parents[1] / "data" / "example_vacancies.csv"
    result = _run_cli(str(source), "--top", "1")
    assert result.returncode == 0
    assert "вакансий принято: 5" in result.stdout
    assert "Москва: 2; 185 000.00 ₽" in result.stdout
    assert "python: 5" in result.stdout
    assert "sql:" not in result.stdout
    assert not result.stderr


def test_cli_reports_missing_file(tmp_path: Path) -> None:
    result = _run_cli(str(tmp_path / "missing.csv"))
    assert result.returncode == 1
    assert "Ошибка входных данных" in result.stderr
    assert "Traceback" not in result.stderr
    assert not result.stdout


@pytest.mark.parametrize("top", ["0", "abc"])
def test_cli_rejects_invalid_top(top: str) -> None:
    result = _run_cli("example.csv", "--top", top)
    assert result.returncode == 2
    assert "--top" in result.stderr
