@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
    if errorlevel 1 goto missing
    where pyw >nul 2>nul
    if not errorlevel 1 (
        start "" pyw -3 "%~dp0judge_launcher.py"
    ) else (
        py -3 "%~dp0judge_launcher.py"
    )
    exit /b
)
where python >nul 2>nul
if errorlevel 1 goto missing
python -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3,11) else 1)" >nul 2>nul
if errorlevel 1 goto missing
python "%~dp0judge_launcher.py"
exit /b
:missing
echo Please install Python 3.11+ with Tcl/Tk support and the Python launcher.
echo Download: https://www.python.org/downloads/windows/
echo Then extract the ZIP and double-click this launcher again.
pause
exit /b 1
