@echo off
setlocal
title CITOdesk - Installation
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if not exist "tools\install_windows.ps1" (
    echo Extract the entire ZIP archive before running install.cmd.
    if not defined CITODESK_NO_PAUSE pause
    popd
    exit /b 1
)
set "CITODESK_POWERSHELL=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if exist "%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe" set "CITODESK_POWERSHELL=%SystemRoot%\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
if /I "%~1"=="-Source" (
    "%CITODESK_POWERSHELL%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_windows.ps1"
) else if exist "%~dp0CITOdesk.exe" (
    "%CITODESK_POWERSHELL%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_release.ps1" %*
) else (
    "%CITODESK_POWERSHELL%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_windows.ps1" %*
)
set "CITODESK_SETUP_EXIT=%errorlevel%"
if not defined CITODESK_NO_PAUSE pause
popd
exit /b %CITODESK_SETUP_EXIT%
