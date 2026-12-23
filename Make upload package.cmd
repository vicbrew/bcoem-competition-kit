@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist "tools\find-python.cmd" (
  echo.
  echo Please unzip the kit first.
  echo.
  echo Close this window, right-click the ZIP file and choose Extract All.
  echo Then open the new folder and double-click this file again.
  echo.
  pause
  exit /b 1
)
call tools\find-python.cmd
if errorlevel 1 exit /b 1
%PY% -B manager.py package
if not errorlevel 1 explorer upload
pause
popd
