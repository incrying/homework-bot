@echo off
rem The whole block is read before git pull can replace this file.
(
  cd /d "%~dp0"
  if not exist .env (
    echo [ERROR] .env not found. Copy your .env into this folder.
    pause
    exit /b 1
  )
  echo Updating...
  git pull --ff-only || echo [WARN] Update failed. Starting the current version.
  python -m pip install -q -r requirements.txt || echo [WARN] Package install failed.
  echo Starting bot. Press Ctrl+C to stop.
  python bot.py
  pause
  exit /b
)
