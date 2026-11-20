@echo off
setlocal
where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0app.py" --supervisor
) else (
    start "" pyw "%~dp0app.py" --supervisor
)
