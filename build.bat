@echo off
title APEX Fisch Macro - Builder
echo ==========================================
echo   APEX Fisch Macro - Building Executable
echo ==========================================
echo.

echo [1/3] Checking Python installation...
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH.
    echo Download it from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)

cd /d "%~dp0APEX"

echo [2/3] Installing dependencies...
pip install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo ERROR: Failed to install dependencies.
    pause
    exit /b 1
)

echo Installing optional GPU capture (dxcam)...
pip install dxcam>=0.3.0 2>nul
if errorlevel 1 (
    echo NOTE: dxcam not available for your Python version - using MSS capture instead.
    echo This is fine, the macro will still work.
)

echo [3/3] Building executable...
echo.
python build.py
if errorlevel 1 (
    echo.
    echo ERROR: Build failed.
    pause
    exit /b 1
)

echo.
echo ==========================================
echo   Build complete!
echo   Your exe is in: APEX\dist
echo ==========================================
echo.
pause
