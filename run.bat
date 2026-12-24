@echo off
setlocal DisableDelayedExpansion
set "ROOT=%~dp0"
if not exist "%ROOT%runtime\windows\pythonw.exe" (
    echo Extract the entire archive before opening Enshrouded Base Transfer.
    pause
    exit /b 1
)
start "" "%ROOT%runtime\windows\pythonw.exe" -B "%ROOT%ensbase_ui.py" %*
