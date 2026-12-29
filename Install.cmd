@echo off
setlocal
chcp 65001 >nul
title DokseoSetup
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%~dp0setup\install.ps1" goto inzip
"%PS%" -NoProfile -ExecutionPolicy Bypass -STA -File "%~dp0setup\install.ps1" -OneClick
set "RESULT=%ERRORLEVEL%"
goto done
:inzip
rem Started from inside the ZIP window: Windows extracts only this file. Find the ZIP, extract it, and go on.
if defined DOKSEO_UNZIPPED goto broken
set "DOKSEO_UNZIPPED=1"
set "DOKSEO_OUT=%TEMP%\DokseoSetup-%RANDOM%%RANDOM%"
"%PS%" -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $d=@($env:DOKSEO_ZIPDIR,(New-Object -ComObject Shell.Application).Namespace('shell:Downloads').Self.Path,[Environment]::GetFolderPath('Desktop')) | Where-Object {$_ -and (Test-Path -LiteralPath $_)}; $z=Get-ChildItem -LiteralPath $d -Filter 'DokseoSetup-Windows*.zip' -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1; if(-not $z){exit 1}; Write-Host ('ZIP: '+$z.FullName); Expand-Archive -LiteralPath $z.FullName -DestinationPath $env:DOKSEO_OUT"
if errorlevel 1 goto broken
if not exist "%DOKSEO_OUT%\DokseoSetup\setup\install.ps1" goto broken
"%PS%" -NoProfile -ExecutionPolicy Bypass -STA -File "%DOKSEO_OUT%\DokseoSetup\setup\install.ps1" -OneClick
set "RESULT=%ERRORLEVEL%"
rmdir /s /q "%DOKSEO_OUT%" 2>nul
goto done
:broken
"%PS%" -NoProfile -Command "Write-Host ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('WklQIO2MjOydvOydhCDrp4jsmrDsiqQg7Jik66W47Kq9IOuLqOy2lOuhnCDriIzrn6wgW+yVley2lSDtkoDquLBd66W8IO2VnCDrkqQsIO2SgOumsCBEb2tzZW9TZXR1cCDtj7TrjZQg7JWI7J2YIEluc3RhbGwuY21k66W8IOuRkCDrsogg7YG066at7ZWY7IS47JqULg=='))) -ForegroundColor Yellow"
set "RESULT=1"
:done
echo.
pause
exit /b %RESULT%
