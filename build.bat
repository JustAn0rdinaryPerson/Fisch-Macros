@echo off
rem Builds dist\FischyMacro\FischyMacro.exe. Share the whole dist\FischyMacro folder.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv || python -m venv .venv || (echo Python 3.10 or newer is needed & pause & exit /b 1)
)
.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock || (pause & exit /b 1)
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name FischyMacro ^
    --icon fisch_macro\assets\icon.ico ^
    --add-data "fisch_macro\settings\descriptions.json;fisch_macro\settings" ^
    --add-data "fisch_macro\data;fisch_macro\data" ^
    --add-data "fisch_macro\assets;fisch_macro\assets" ^
    FischyMacro.pyw || (pause & exit /b 1)
echo.
echo Done: dist\FischyMacro\FischyMacro.exe
pause
