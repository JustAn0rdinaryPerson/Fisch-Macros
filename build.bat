@echo off
rem Builds dist\FischMacro\FischMacro.exe. Share the whole dist\FischMacro folder.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv || python -m venv .venv || (echo Python 3.10 or newer is needed & pause & exit /b 1)
)
.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock || (pause & exit /b 1)
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name FischMacro ^
    --icon fisch_macro\assets\icon.ico ^
    --add-data "fisch_macro\settings\descriptions.json;fisch_macro\settings" ^
    --add-data "fisch_macro\data;fisch_macro\data" ^
    --add-data "fisch_macro\assets;fisch_macro\assets" ^
    FischMacro.pyw || (pause & exit /b 1)
echo.
echo Done: dist\FischMacro\FischMacro.exe
pause
