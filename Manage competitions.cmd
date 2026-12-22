@echo off
setlocal
pushd "%~dp0" || exit /b 1
python -B manager.py
if errorlevel 1 pause
popd
