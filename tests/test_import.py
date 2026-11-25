"""Первый тест: пакет устанавливается и импортируется."""

from __future__ import annotations

import vacancy_analyzer


def test_package_imports_and_exposes_version() -> None:
    assert vacancy_analyzer.__version__ == "0.1.0"
