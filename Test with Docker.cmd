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
echo This creates temporary test competitions with made-up data, then removes them.
echo Your own competitions are not touched. The first run can take 15 minutes or more.
%PY% -B selftest.py
%PY% -B selftest_public.py
pause
popd
