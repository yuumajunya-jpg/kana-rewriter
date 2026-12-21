@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto install
py -3.12 -m venv .venv
if errorlevel 1 python -m venv .venv
:install
"%PY%" -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8, 'Install 64-bit Python 3.12'"
if errorlevel 1 goto fail
"%PY%" -m pip install --only-binary=:all: -r requirements-onnx.txt llama_cpp_python-0.3.36-py3-none-win_amd64.whl
if errorlevel 1 goto fail
"%PY%" check_mini_office.py config.toml
if errorlevel 1 goto fail
echo Setup complete.
exit /b 0
:fail
echo Setup failed. See README.md.
pause
exit /b 1
