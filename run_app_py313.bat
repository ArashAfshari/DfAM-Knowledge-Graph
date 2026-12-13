@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if exist "%PY%" (
    "%PY%" app.py
) else (
    python app.py
)
pause
