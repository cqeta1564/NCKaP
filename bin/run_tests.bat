@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0.."
python -m unittest discover -s test -v
set TEST_EXIT_CODE=%errorlevel%
if /i not "%1"=="--no-pause" (
    echo.
    pause
)
exit /b %TEST_EXIT_CODE%
