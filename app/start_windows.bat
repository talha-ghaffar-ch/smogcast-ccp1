@echo off
rem start_windows.bat -- double-click to start SmogCast.
rem The first start makes a private Python folder (.venv) with the two packages of the Word report.
cd /d "%~dp0"
where python >nul 2>nul || (echo Python was not found. Install it, see "Quick start" in README.md. & pause & exit /b 1)
set "PY=.venv\Scripts\python.exe"
rem A .venv that was copied from another computer does not work, so test it and make it again.
%PY% -c "import docx, matplotlib" >nul 2>nul || (
    echo Preparing SmogCast, only this first time ...
    python -m venv --clear .venv && %PY% -m pip install -q --disable-pip-version-check -r requirements.txt
)
rem Without internet the app still works, only without Word reports.
%PY% -c "import docx, matplotlib" >nul 2>nul || set "PY=python"
%PY% server.py %*
if errorlevel 1 pause
