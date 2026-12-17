@echo off
cd /d "%~dp0"
if exist "%~dp0.venv-build\Scripts\pythonw.exe" (
    start "" "%~dp0.venv-build\Scripts\pythonw.exe" "%~dp0app.pyw" %*
) else (
    start "" pythonw "%~dp0app.pyw" %*
)
