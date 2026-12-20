@echo off
rem dev.py, with whatever Python there is: .\dev build
setlocal
set "SPECTER_DEV_CALLED=.\dev"
set "PYTHON_TO_USE="
call :try py -3
call :try python
call :try python3
if defined PYTHON_TO_USE goto run
where uv >nul 2>nul
if not errorlevel 1 set "PYTHON_TO_USE=uv run --no-project --python 3.12"
if defined PYTHON_TO_USE goto run
echo Specter needs uv (https://docs.astral.sh/uv/), or Python 3.10 or newer. Neither is installed here. 1>&2
exit /b 1

:run
%PYTHON_TO_USE% "%~dp0dev.py" %*
exit /b %errorlevel%

:try
if defined PYTHON_TO_USE exit /b 0
rem 0x30a0000 is 3.10. The "python" that only opens the Microsoft Store fails here, too.
%* -c "import sys; sys.exit(sys.hexversion // 0x30a0000 == 0)" >nul 2>nul
if not errorlevel 1 set "PYTHON_TO_USE=%*"
exit /b 0
