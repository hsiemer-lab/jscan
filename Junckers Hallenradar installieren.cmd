@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
    py -3 "Junckers Hallenradar Setup.py" %*
) else (
    python "Junckers Hallenradar Setup.py" %*
)
if errorlevel 1 (
    echo Junckers Hallenradar braucht Python 3.9 oder neuer mit Tkinter.
    echo Python fuer Windows: https://www.python.org/downloads/windows/
    pause
    exit /b 1
)
