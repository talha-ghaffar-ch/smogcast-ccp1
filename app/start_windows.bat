@echo off
rem start_windows.bat -- double-click to start SmogCast.
rem The first start makes a private Python folder (.venv) with the two packages of the Word report.
cd /d "%~dp0"
if not exist .venv\ready (
    echo Preparing SmogCast, only this first time ...
    python -m venv .venv && .venv\Scripts\python -m pip install -q -r requirements.txt && echo ok> .venv\ready
)
if exist .venv\ready (.venv\Scripts\python server.py %*) else (python server.py %*)
if errorlevel 1 pause
