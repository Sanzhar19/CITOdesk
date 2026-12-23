@echo off
setlocal
title CITOdesk - Demo
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if exist ".setup\demo-ready" goto launch
echo First start: preparing the demo database. Please wait...
set "CITODESK_NO_PAUSE=1"
call "%~dp0install.cmd" -Demo
if errorlevel 1 goto fail
if not exist ".setup" mkdir ".setup"
type nul > ".setup\demo-ready"
:launch
echo Login: admin@demo.test   Password: DemoClinic123
call "%~dp0run.cmd" --demo
popd
exit /b 0
:fail
echo.
echo The database was not prepared. See .setup\install.log and README.md.
pause
popd
exit /b 1
