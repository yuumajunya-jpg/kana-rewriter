@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title Kana Rewriter - LLM-jp 150M K
set "PYTHONPATH=%CD%\models\completion-eval\deps"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
set "CFG=config.onnx-business-k.toml"
if /i "%~1"=="--check" (
    "%PY%" -c "from kana_rewriter.preview import LivePreview" || exit /b 1
    "%PY%" -m kana_rewriter.check_onnx "%CFG%" || exit /b 1
    exit /b 0
)
echo LLM-jp 150M K - Alt+Enter: accept prediction / Ctrl+C: quit
"%PY%" -m kana_rewriter --config "%CFG%"
if errorlevel 1 (
    echo Startup or runtime error.
    pause
    exit /b 1
)
