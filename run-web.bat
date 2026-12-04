@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"

if not exist "%PY%" (
    echo Preparing Python environment, this may take a minute.
    python -m venv .venv || goto :error
    "%PY%" -m pip install -e . || goto :error
) else (
    "%PY%" -c "import vacancy_analyzer.web" 2>nul || "%PY%" -m pip install -e . || goto :error
)

"%PY%" -m vacancy_analyzer.web %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo The server stopped with code %RC%.
pause
exit /b %RC%

:error
echo Failed to prepare the environment. Install Python 3.10 or newer and try again.
pause
exit /b 1
