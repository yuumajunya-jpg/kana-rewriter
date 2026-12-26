@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=models\completion-eval\deps"
".venv\Scripts\python.exe" -X utf8 -m scripts.pause_probe models/minicpm5-ja-q4.gguf --adapter models/mini-mailplus.gguf --interactive
if errorlevel 1 pause


