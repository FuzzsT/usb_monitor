@echo off
cd /d "%~dp0"
py -3 -c "import tkinter" || goto error
py -3 monitor.py
if errorlevel 1 goto error
exit /b 0
:error
echo Check Python 3.11+ with Tk and py launcher.
pause
exit /b 1
