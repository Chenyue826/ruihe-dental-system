@echo off
setlocal
cd /d "%~dp0"
if exist ".venv-win\Scripts\python.exe" goto dependencies
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -m venv .venv-win
) else (
  python -m venv .venv-win
)
if errorlevel 1 goto failed
:dependencies
".venv-win\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,12), 'Python 3.12 or newer is required'"
if errorlevel 1 goto failed
".venv-win\Scripts\python.exe" -c "import fastapi,uvicorn,pydantic" >nul 2>nul
if errorlevel 1 (
  ".venv-win\Scripts\python.exe" -m pip install -r requirements.lock.txt
  if errorlevel 1 goto failed
)
".venv-win\Scripts\python.exe" run.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo ADC did not start. Check the error above. Python 3.12+ is required.
pause
exit /b 1
