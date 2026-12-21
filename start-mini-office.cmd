@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONPATH=%CD%\models\completion-eval\deps"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
if /i "%~1"=="--check" (
    "%PY%" -m scripts.check_mini_office config.mini-office.toml
    exit /b
)
"%PY%" -m kana_rewriter --config config.mini-office.toml
if errorlevel 1 pause
