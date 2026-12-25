@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto setup
where py >nul 2>nul
if errorlevel 1 (
  python -m venv .venv
) else (
  py -3 -m venv .venv
)
if errorlevel 1 goto fail
:setup
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m student_learning_system.scripts.initialize_database
if errorlevel 1 goto fail
echo Local demo only. See http://127.0.0.1:8000/docs
".venv\Scripts\python.exe" -m uvicorn student_learning_system.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto fail
exit /b 0
:fail
echo Please check Python 3.11+, MySQL configuration, package installation and port 8000.
pause
exit /b 1
