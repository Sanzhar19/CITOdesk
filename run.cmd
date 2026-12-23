@echo off
setlocal
title CITOdesk
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if /I "%~1"=="--source" goto source
if exist "%~dp0CITOdesk.exe" (
    start "" "%~dp0CITOdesk.exe" %*
    popd
    exit /b 0
)
if not exist ".venv\Scripts\python.exe" goto setup
if not exist ".venv\Scripts\pythonw.exe" goto setup
".venv\Scripts\python.exe" -c "from PySide6.QtWidgets import QApplication; import pyodbc,dotenv" >nul 2>&1
if errorlevel 1 goto setup
".venv\Scripts\python.exe" -m tools.check_database >nul 2>&1
if errorlevel 1 goto database
goto launch
:setup
echo CITOdesk is not installed. Run install.cmd first, then run.cmd.
goto fail
:database
echo SQL Server is not ready. Run install.cmd to check and prepare the database.
goto fail
:launch
start "" ".venv\Scripts\pythonw.exe" main.py %*
if errorlevel 1 goto fail
popd
exit /b 0
:fail
echo.
echo The application was not opened. See README.md and .setup\install.log.
if not defined CITODESK_RUN_NO_PAUSE pause
popd
exit /b 1
:source
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\run_source.ps1"
set "CITODESK_SOURCE_EXIT=%errorlevel%"
popd
exit /b %CITODESK_SOURCE_EXIT%
