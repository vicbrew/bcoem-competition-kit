@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo This creates temporary test competitions with made-up data, then removes them.
echo Your own competitions are not touched. The first run can take 15 minutes or more.
python -B selftest.py
python -B selftest_public.py
pause
popd
