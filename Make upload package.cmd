@echo off
setlocal
pushd "%~dp0" || exit /b 1
python -B manager.py package
if not errorlevel 1 explorer upload
pause
popd
