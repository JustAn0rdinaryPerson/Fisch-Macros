@echo off
rem Builds dist\FischyMacro\FischyMacro.exe. Share the whole dist\FischyMacro folder.
rem Run from the repo root (this file lives in installer\).
cd /d "%~dp0.."
if not exist .venv\Scripts\python.exe (
    py -3 -m venv .venv || python -m venv .venv || (echo Python 3.10 or newer is needed & pause & exit /b 1)
)
.venv\Scripts\python.exe -m pip install --require-hashes -r requirements\dev.lock || (pause & exit /b 1)
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name FischyMacro ^
    --icon fisch_macro\assets\icon.ico ^
    --add-data "fisch_macro\settings\descriptions.json;fisch_macro\settings" ^
    --add-data "fisch_macro\data;fisch_macro\data" ^
    --add-data "fisch_macro\assets;fisch_macro\assets" ^
    --paths . ^
    installer\FischyMacro.pyw || (pause & exit /b 1)
echo.
echo Done: dist\FischyMacro\FischyMacro.exe
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    "%ISCC%" installer\FischyMacro.iss && echo Installer: dist\installer\
) else (
    echo Install Inno Setup 6 to also build the setup .exe: https://jrsoftware.org/isdl.php
)
pause
