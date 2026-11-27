@echo off
rem LC420 Meter launcher (Windows)
rem Prefers pythonw (no console). Tries: py launcher -> pythonw on PATH -> python.exe
cd /d "%~dp0"
set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Launcher\pyw.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Launcher\pyw.exe"
if not defined PY (for /f "delims=" %%i in ('where pyw.exe 2^>nul') do if not defined PY set "PY=%%i")
if not defined PY (for /f "delims=" %%i in ('where pythonw.exe 2^>nul') do if not defined PY set "PY=%%i")
if defined PY (
  start "" "%PY%" "%~dp0lc420_meter.py"
) else (
  rem fallback: console python
  start "" python "%~dp0lc420_meter.py"
)
