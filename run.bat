@echo off
rem Runs Fischy Macro from source. First run creates a local Python environment in .venv.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    echo Setting up for the first time, this takes a minute...
    py -3 -m venv .venv || python -m venv .venv || (echo Python 3.10 or newer is needed: https://www.python.org/downloads/ & pause & exit /b 1)
    .venv\Scripts\python.exe -m pip install --require-hashes -r requirements\app.lock || (pause & exit /b 1)
)
start "" .venv\Scripts\pythonw.exe -m fisch_macro
