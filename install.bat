@echo off
title Locky – Setup
echo.
echo  ██╗      ██████╗  ██████╗██╗  ██╗██╗   ██╗
echo  ██║     ██╔═══██╗██╔════╝██║ ██╔╝╚██╗ ██╔╝
echo  ██║     ██║   ██║██║     █████╔╝  ╚████╔╝
echo  ██║     ██║   ██║██║     ██╔═██╗   ╚██╔╝
echo  ███████╗╚██████╔╝╚██████╗██║  ██╗   ██║
echo  ╚══════╝ ╚═════╝  ╚═════╝╚═╝  ╚═╝   ╚═╝
echo.
echo  Deep focus. Zero distractions.
echo ────────────────────────────────────────────
echo.

:: Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo  [ERROR] Python not found.
    echo  Install Python 3.10+ from https://python.org and re-run this script.
    echo.
    pause
    exit /b 1
)

for /f "tokens=*" %%v in ('python --version') do echo  Found: %%v
echo.

echo  Installing dependencies...
pip install -r requirements.txt --quiet
if %errorlevel% neq 0 (
    echo  [ERROR] pip install failed.
    pause
    exit /b 1
)

echo  Done!
echo.
echo ────────────────────────────────────────────
echo.
echo  To start Locky run:
echo    python locky.py
echo.
echo  Locky will ask for administrator access (required to
echo  block apps and enforce Chrome website restrictions).
echo.
echo  First launch also registers a watchdog task in Windows
echo  Task Scheduler so Locky restarts automatically if killed.
echo.
pause
