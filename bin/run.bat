@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0.."
python src\main.py %*
if errorlevel 1 (
    echo.
    echo Aplikace skoncila s chybovym kodem %errorlevel%.
    pause
)
