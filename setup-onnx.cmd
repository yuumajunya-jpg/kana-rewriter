@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.12 -m venv .venv
if errorlevel 1 python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
:install
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8, 'Install 64-bit Python 3.12'"
if errorlevel 1 goto fail
"%PY%" -m pip install --only-binary=:all: -r requirements-onnx.txt
if errorlevel 1 goto fail
if not exist "models\onnx\zenz.onnx" (
  echo Copy the models folder from the ONNX model bundle before starting.
  exit /b 0
)
set "CONFIG=config.onnx.toml"
if exist "launch.py" set "CONFIG=config.toml"
"%PY%" -m kana_rewriter.check_onnx "%CONFIG%"
if errorlevel 1 goto fail
echo Setup complete.
exit /b 0
:fail
echo Setup failed. See README.md.
pause
exit /b 1
