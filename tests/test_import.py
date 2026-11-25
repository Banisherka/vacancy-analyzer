"""Проверка импорта и метаданных установленного пакета."""

from importlib.metadata import version

import vacancy_analyzer


def test_package_version_matches_installed_metadata() -> None:
    assert vacancy_analyzer.__version__ == version("vacancy-analyzer")
