@echo off
rem Used by the other .cmd files. Sets PY to a Python that is new enough, even one missing from PATH.
set TRY=-c "import sys; sys.exit(not sys.version_info.__ge__((3, 10)))"
set "PY=python"
%PY% %TRY% <nul >nul 2>&1 && exit /b 0
set "PY=py -3"
%PY% %TRY% <nul >nul 2>&1 && exit /b 0
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do (
  set PY="%%~D\python.exe"
  "%%~D\python.exe" %TRY% <nul >nul 2>&1 && exit /b 0
)
echo.
echo Python is needed, and it was not found on this computer.
echo.
echo Python is a free program that runs the competition manager.
echo If you already have it, it may be too old. You need version 3.10 or newer.
echo.
echo   1. Download Python from https://www.python.org/downloads/
echo   2. Run the installer. On its first screen, tick "Add python.exe to PATH".
echo   3. When it finishes, close this window and double-click the file again.
echo.
choice /c YN /m "Open the download page now"
if errorlevel 2 exit /b 1
if errorlevel 1 start "" https://www.python.org/downloads/
exit /b 1
