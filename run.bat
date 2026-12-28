@echo off
cd /d "%~dp0"
if not exist .env (
  echo [ERROR] .env not found. Copy your .env into this folder.
  pause
  exit /b 1
)

set "VENV=.venv\Scripts\python.exe"
"%VENV%" -c "import pip" >nul 2>nul && goto ready

set "PY="
call :try py -3
call :try python
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do call :try "%%~D\python.exe"
for /d %%D in ("%APPDATA%\uv\python\cpython-3*") do call :try "%%~D\python.exe"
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
echo Preparing .venv for the first run. This can take a minute...
%PY% -m venv --clear .venv
if errorlevel 1 (
  echo [ERROR] Could not create .venv.
  pause
  exit /b 1
)

:ready
"%VENV%" -m pip install -q --disable-pip-version-check -r requirements.txt || echo [WARN] Package install failed.
"%VENV%" bot.py %*
pause
exit /b

rem Keeps the first Python that really runs. The Microsoft Store placeholder fails here.
:try
if defined PY exit /b
%* -c "import sys, ssl, venv, ensurepip; sys.exit(sys.version_info[:2] < (3, 9))" >nul 2>nul && set PY=%*
exit /b
