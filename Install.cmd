@echo off
setlocal
chcp 65001 >nul
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0setup\install.ps1" -Interactive
set "RESULT=%ERRORLEVEL%"
echo.
pause
exit /b %RESULT%
