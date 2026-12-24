@echo off
setlocal DisableDelayedExpansion
set "ROOT=%~dp0"
set "PYTHONW=%ROOT%runtime\windows\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=%ROOT%.venv\Scripts\pythonw.exe"
if not exist "%PYTHONW%" (
    echo See Run from a Git clone in README.md, or extract the portable ZIP.
    pause
    exit /b 1
)
start "" "%PYTHONW%" -B "%ROOT%ensbase_ui.py" %*
