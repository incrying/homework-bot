@echo off
cd /d "%~dp0"
if not exist .env (
  echo [ERROR] .env not found. Copy your .env into this folder.
  pause
  exit /b 1
)

set "PY="
call :try py -3
call :try python
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do call :try "%%~D\python.exe"
for %%D in ("%USERPROFILE%" "%LOCALAPPDATA%" "%ProgramData%" "C:") do (
  call :try "%%~D\anaconda3\python.exe"
  call :try "%%~D\miniconda3\python.exe"
)
if not defined PY (
  echo [ERROR] Python 3.9 or newer was not found.
  echo Install it from https://www.python.org/downloads/ and try again.
  pause
  exit /b 1
)

echo Using: %PY%
%PY% -m pip install -q -r requirements.txt || echo [WARN] Package install failed.
%PY% bot.py %*
pause
exit /b

rem Keeps the first Python that really runs. The Microsoft Store placeholder fails here.
:try
if defined PY exit /b
%* -c "import sys, ssl, pip; sys.exit(sys.version_info[:2] < (3, 9))" >nul 2>nul && set PY=%*
exit /b
