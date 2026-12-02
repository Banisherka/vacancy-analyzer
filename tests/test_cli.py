import os
import subprocess
import sys
from pathlib import Path
from sysconfig import get_path

import pytest


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "vacancy_analyzer", *args],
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


def test_installed_command_writes_redirected_report_in_utf8(tmp_path: Path) -> None:
    name = "vacancy-analyzer.exe" if os.name == "nt" else "vacancy-analyzer"
    command = Path(get_path("scripts")) / name
    source = Path(__file__).resolve().parents[1] / "data" / "example_vacancies.csv"
    target = tmp_path / "report.txt"
    with target.open("wb") as output:
        result = subprocess.run(
            [str(command), str(source)], stdout=output, stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONIOENCODING": "cp1251", "PYTHONUTF8": "0"},
            check=False, timeout=20,
        )

    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    assert "Москва: 2; 185 000.00 ₽" in target.read_text(encoding="utf-8")


@pytest.mark.parametrize("top", ["0", "abc", "1_0"])
def test_cli_rejects_invalid_top(top: str) -> None:
    result = _run_cli("example.csv", "--top", top)
    assert result.returncode == 2
    assert "--top" in result.stderr
