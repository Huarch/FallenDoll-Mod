@echo off
setlocal DisableDelayedExpansion
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
set "FDVR_PACKAGE_DIR=%~dp0"
set "FDVR_PRIMARY_HAND=Right"
set "FDVR_ENABLE_FOLLOW=0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& (Join-Path $env:FDVR_PACKAGE_DIR 'Uninstall-Mod.ps1')"
if errorlevel 1 echo Installation or removal did not complete. Read the error above.
pause
