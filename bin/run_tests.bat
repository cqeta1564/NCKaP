@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0.."
python -m unittest discover -s test -v
if errorlevel 1 (
    echo.
    echo Nektere testy selhaly.
    exit /b 1
)
