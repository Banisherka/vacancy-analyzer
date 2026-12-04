@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Первый запуск. Создаю окружение и устанавливаю зависимости.
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -e . || goto :error
)

".venv\Scripts\python.exe" -m vacancy_analyzer.web %*
pause
exit /b 0

:error
echo Не удалось подготовить окружение. Проверьте, что установлен Python 3.10 или новее.
pause
exit /b 1
